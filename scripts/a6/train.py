"""A6 fine-tune: shared encoder + 6 softmax heads. One process = one main run (encoder x seed) or one CV fold.

Main run: train on train_label_set; early stopping on the val headline macro-F1 (eval view: merges applied, thin
classes left out); one temperature per head fitted on val; test_silver metrics on all rows and on ambiguous=false,
with paired bootstrap CIs and ECE before/after calibration; model saved as fp16 safetensors.
CV fold: stratified K-fold over train_label_set + val (thin classes spread evenly over folds), fixed epochs (no
early stopping, no peeking at the held-out fold), out-of-fold probabilities saved for the thin-class report.

  python -I -u -X utf8 scripts/a6/train.py --data D/labeled.parquet --schema D/label_schema.json \
         --encoder marbertv2 --seed 13 --out runs/marbertv2_s13
  python -I -u -X utf8 scripts/a6/train.py ... --encoder jeb --jeb-dir models/jeb --seed 13 \
         --cv-folds 5 --cv-fold 0 --epochs 4 --out cv/jeb_f0
CPU smoke test: add --device cpu --max-steps 1 --epochs 1 --bootstrap 200 [--random-init]
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True)
    ap.add_argument("--schema", required=True)
    ap.add_argument("--encoder", required=True, choices=["marbertv2", "jeb"])
    ap.add_argument("--jeb-dir")
    ap.add_argument("--random-init", action="store_true", help="smoke test only: no pretrained weights")
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--schedule-epochs", type=int, default=0,
                    help="LR schedule length in epochs (0 = --epochs). CV folds use the main runs' 8 and stop at E*")
    ap.add_argument("--patience", type=int, default=2)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--eval-batch-size", type=int, default=128)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--head-lr", type=float, default=5e-4)
    ap.add_argument("--weight-decay", type=float, default=0.01)
    ap.add_argument("--warmup", type=float, default=0.1)
    ap.add_argument("--grad-clip", type=float, default=1.0)
    ap.add_argument("--max-len", type=int, default=192)
    ap.add_argument("--pool", choices=["mean", "cls"], default="mean")
    ap.add_argument("--dropout", type=float, default=0.1)
    ap.add_argument("--loss", choices=["wce", "focal", "ce"], default="wce")
    ap.add_argument("--cw-power", type=float, default=0.5, help="class weight = (n_max/n_c)^power (0.5 = sqrt)")
    ap.add_argument("--cw-cap", type=float, default=10.0)
    ap.add_argument("--focal-gamma", type=float, default=2.0)
    ap.add_argument("--ambiguous-weight", type=float, default=0.5, help="sample weight of ambiguous=true rows")
    ap.add_argument("--no-meta", action="store_true", help="text only (no app/stars prefix)")
    ap.add_argument("--no-train-merge", action="store_true", help="keep sme_merchant_tools as its own class")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--max-steps", type=int, default=0, help="stop after N optimizer steps (smoke test)")
    ap.add_argument("--bootstrap", type=int, default=2000)
    ap.add_argument("--boot-seed", type=int, default=12345)
    ap.add_argument("--cv-folds", type=int, default=0)
    ap.add_argument("--cv-fold", type=int, default=-1)
    ap.add_argument("--cv-seed", type=int, default=20261223)
    ap.add_argument("--no-save-model", action="store_true")
    ap.add_argument("--temp-min-minority", type=int, default=10,
                    help="fit a head's temperature only if val has at least this many rows outside its majority "
                         "class; otherwise, or if the fit hits the search bound, T=1 (uncalibrated) and flagged")
    return ap.parse_args(argv)


def class_weights(y, sw, k, power, cap):
    cnt = np.bincount(y, weights=sw, minlength=k).astype(np.float64)
    w = np.ones(k)
    present = cnt > 0
    if power > 0 and present.any():
        w[present] = np.minimum((cnt[present].max() / cnt[present]) ** power, cap)
        w[~present] = cap
        w = w / ((cnt / cnt.sum()) * w).sum()
    return w, cnt


def main(argv=None):
    a = parse_args(argv)
    import torch
    import torch.nn.functional as F

    t_start = time.time()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cv_mode = a.cv_folds > 0
    if cv_mode and not (0 <= a.cv_fold < a.cv_folds):
        raise SystemExit("--cv-fold must be in [0, --cv-folds)")
    C.set_seed(a.seed)
    dev = C.pick_device(a.device)
    if dev.type == "cuda":
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
    schema = json.loads(Path(a.schema).read_text(encoding="utf-8"))
    space = C.LabelSpace(schema, train_merge={} if a.no_train_merge else None)
    df = pd.read_parquet(a.data)
    Y = space.encode_labels(df)
    amb = df["ambiguous"].to_numpy(bool)
    split = df["split"].to_numpy()

    if cv_mode:
        pool = np.flatnonzero(np.isin(split, ["train_label_set", "val"]))
        fold = C.cv_assign(df.iloc[pool], space, a.cv_folds, a.cv_seed)
        tr, te, va = pool[fold != a.cv_fold], pool[fold == a.cv_fold], None
    else:
        tr, va, te = (np.flatnonzero(split == s) for s in C.SPLITS_LABELED)
    if len(tr) == 0 or len(te) == 0:
        raise SystemExit("empty train or test partition")

    t0 = time.time()
    tok, enc, src = C.build_encoder(a.encoder, a.jeb_dir, a.random_init)
    pad_id = tok.pad_token_id
    seqs = C.encode(tok, df["text"].tolist(), df["app_key"].tolist(), df["rating"].tolist(), a.max_len,
                    meta=not a.no_meta)
    lengths = np.array([len(s) for s in seqs])
    model = C.make_model(enc, space.native, pool=a.pool, dropout=a.dropout).to(dev)
    t_load = time.time() - t0
    print(f"[{out.name}] encoder {src} | device {dev} | train {len(tr)} val {0 if va is None else len(va)} "
          f"test {len(te)} | tokens/row mean {lengths.mean():.1f} max {lengths.max()} | load {t_load:.1f}s", flush=True)

    sw = np.where(amb, a.ambiguous_weight, 1.0)
    power = 0.0 if a.loss == "ce" else a.cw_power
    cw, cnts = {}, {}
    for h in C.HEADS:
        w, c = class_weights(Y[h][tr], sw[tr], len(space.native[h]), power, a.cw_cap)
        cw[h], cnts[h] = torch.tensor(w, dtype=torch.float32, device=dev), c
    Yt = {h: torch.tensor(Y[h], dtype=torch.long) for h in C.HEADS}
    SWt = torch.tensor(sw, dtype=torch.float32)

    no_decay = ("bias", "LayerNorm.weight", "LayerNorm.bias")
    enc_dec = [p for n, p in model.encoder.named_parameters() if not n.endswith(no_decay)]
    enc_nod = [p for n, p in model.encoder.named_parameters() if n.endswith(no_decay)]
    groups = [{"params": enc_dec, "lr": a.lr, "weight_decay": a.weight_decay},
              {"params": enc_nod, "lr": a.lr, "weight_decay": 0.0},
              {"params": list(model.heads.parameters()), "lr": a.head_lr, "weight_decay": a.weight_decay}]
    opt = torch.optim.AdamW(groups, betas=(0.9, 0.999), eps=1e-8, fused=dev.type == "cuda")
    steps_per_epoch = math.ceil(len(tr) / a.batch_size)
    total = a.max_steps if a.max_steps else (a.schedule_epochs or a.epochs) * steps_per_epoch
    warm = max(1, int(a.warmup * total))
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else max(0.0, (total - s) / max(1, total - warm)))
    _, amp_dt = C.amp(dev)
    scaler = torch.amp.GradScaler("cuda") if amp_dt == torch.float16 else None
    rng = np.random.default_rng(a.seed)

    def head_losses(logits, ids):
        tot = 0.0
        swb = SWt[ids].to(dev)
        for h in C.HEADS:
            yb = Yt[h][ids].to(dev)
            logp = F.log_softmax(logits[h].float(), dim=-1)
            lp = logp.gather(1, yb[:, None]).squeeze(1)
            term = -lp if a.loss != "focal" else -((1 - lp.exp()) ** a.focal_gamma) * lp
            tot = tot + (swb * cw[h][yb] * term).sum() / swb.sum()
        return tot

    def eval_on(idx, T=None):
        lg = C.predict_logits(model, [seqs[i] for i in idx], dev, pad_id, a.eval_batch_size)
        probs = {h: C.softmax(lg[h], 1.0 if T is None else T[h]) for h in C.HEADS}
        return lg, probs

    curve, best_score, best_state, best_ep, bad, step = [], -math.inf, None, 0, 0, 0
    t_train0 = time.time()
    for ep in range(1, a.epochs + 1):
        model.train()
        te0, losses = time.time(), []
        for b in C.length_batches(lengths[tr], a.batch_size, shuffle=True, rng=rng):
            ids = tr[b]
            x, att = C.collate([seqs[i] for i in ids], pad_id)
            x, att = x.to(dev, non_blocking=True), att.to(dev, non_blocking=True)
            ctx, _ = C.amp(dev)
            with ctx:
                logits = model(x, att)
            loss = head_losses(logits, torch.from_numpy(ids))
            opt.zero_grad(set_to_none=True)
            if scaler:
                scaler.scale(loss).backward()
                scaler.unscale_(opt)
            else:
                loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), a.grad_clip)
            if scaler:
                scaler.step(opt)
                scaler.update()
            else:
                opt.step()
            sched.step()
            losses.append(float(loss.detach()))
            step += 1
            if a.max_steps and step >= a.max_steps:
                break
        rec = {"epoch": ep, "steps": step, "train_loss": float(np.mean(losses)), "epoch_s": time.time() - te0}
        if va is not None:
            _, pv = eval_on(va)
            ev = C.evaluate(space, pv, {h: Y[h][va] for h in C.HEADS})
            score = ev["headline"] if math.isfinite(ev["headline"]) else -math.inf
            rec.update(val_headline=ev["headline"], val_macro={h: ev["heads"][h]["macro_f1"] for h in C.HEADS})
            if score > best_score + 1e-9 or best_state is None:
                best_score, best_ep, bad = score, ep, 0
                best_state = {k: v.detach().to("cpu", copy=True) for k, v in model.state_dict().items()}
            else:
                bad += 1
            mac = " ".join(f"{h[:2]} {ev['heads'][h]['macro_f1']:.3f}" for h in space.headline_heads)
            print(f"  ep {ep} loss {rec['train_loss']:.4f} val {ev['headline']:.4f} [{mac}] {rec['epoch_s']:.1f}s",
                  flush=True)
        else:
            best_ep = ep
            print(f"  ep {ep} loss {rec['train_loss']:.4f} {rec['epoch_s']:.1f}s", flush=True)
        curve.append(rec)
        if (va is not None and bad >= a.patience) or (a.max_steps and step >= a.max_steps):
            break
    t_train = time.time() - t_train0
    if best_state is not None:
        model.load_state_dict(best_state)
    del best_state

    meta = {"a6_version": C.A6_VERSION, "run": out.name, "encoder": a.encoder, "encoder_source": src,
            "seed": a.seed, "mode": "cv" if cv_mode else "main", "args": vars(a), "device": str(dev),
            "gpu": torch.cuda.get_device_name(0) if dev.type == "cuda" else None, "label_space": space.describe(),
            "train_label_counts": {h: dict(zip(space.native[h], cnts[h].round(2).tolist())) for h in C.HEADS},
            "class_weights": {h: dict(zip(space.native[h], cw[h].cpu().numpy().round(4).tolist())) for h in C.HEADS},
            "n": {"train": int(len(tr)), "val": int(0 if va is None else len(va)), "test": int(len(te))},
            "best_epoch": int(best_ep), "epochs_run": len(curve), "steps": int(step), "curve": curve}

    if cv_mode:
        lg, probs = eval_on(te)
        rows = {"review_uid": df["review_uid"].to_numpy()[te], "split": split[te],
                "fold": np.full(len(te), a.cv_fold), "ambiguous": amb[te]}
        for h in C.HEADS:
            rows[f"{h}__y"] = Y[h][te]
            for j, c in enumerate(space.native[h]):
                rows[f"{h}__{c}"] = probs[h][:, j].astype(np.float32)
        pd.DataFrame(rows).to_parquet(out / "oof.parquet", index=False)
        ev = C.evaluate(space, probs, {h: Y[h][te] for h in C.HEADS})
        meta.update(fold=a.cv_fold, cv_folds=a.cv_folds, cv_seed=a.cv_seed, fold_eval=ev)
    else:
        lv, pv = eval_on(va)
        lt, pt_raw = eval_on(te)
        yv = {h: Y[h][va] for h in C.HEADS}
        yt = {h: Y[h][te] for h in C.HEADS}
        # Temperature per head on val. Fallback to T=1 (and a flag) when val cannot pin it down: too few rows outside
        # the majority class (escalation: val has 1 SAMA row), or a fit at the search bound (run 1: T_esc = 0.05,
        # which saturates every corpus probability to 0/1 in float32).
        temps, temps_fitted, temp_fallback = {}, {}, {}
        for h in C.HEADS:
            minority = int(len(yv[h]) - np.bincount(yv[h], minlength=lv[h].shape[1]).max())
            t = C.fit_temperature(lv[h], yv[h])
            temps_fitted[h] = t
            if minority < a.temp_min_minority:
                temp_fallback[h] = f"val has {minority} row(s) outside the majority class (< {a.temp_min_minority})"
            elif t <= 0.051 or t >= 19.9:
                temp_fallback[h] = f"fitted T={t:.4g} is at the search bound"
            temps[h] = 1.0 if h in temp_fallback else t
        pv_cal = {h: C.softmax(lv[h], temps[h]) for h in C.HEADS}
        pt_cal = {h: C.softmax(lt[h], temps[h]) for h in C.HEADS}
        clear = ~amb[te]
        meta.update(
            temperatures=temps,
            val=C.evaluate(space, pv_cal, yv),
            val_uncalibrated={h: {k: v for k, v in r.items() if k in ("ece", "nll")}
                              for h, r in C.evaluate(space, pv, yv)["heads"].items()},
            test=C.evaluate(space, pt_cal, yt, n_boot=a.bootstrap, seed=a.boot_seed),
            test_uncalibrated=C.evaluate(space, pt_raw, yt, n_boot=a.bootstrap, seed=a.boot_seed),
            test_non_ambiguous=C.evaluate(space, {h: pt_cal[h][clear] for h in C.HEADS},
                                          {h: yt[h][clear] for h in C.HEADS}, n_boot=a.bootstrap, seed=a.boot_seed),
        )
        ev_idx = np.concatenate([va, te])
        pred_ev = {h: np.concatenate([pv[h].argmax(1), pt_raw[h].argmax(1)]) for h in C.HEADS}
        thin = {}
        for h, c in space.thin + [t for t in C.CV_EXTRA if t not in space.thin]:
            j = space.native_idx[h][c]
            thin[f"{h}:{c}"] = {"val_support": int((Y[h][va] == j).sum()), "test_support": int((Y[h][te] == j).sum()),
                                "val_plus_test": C.binary_report(Y[h][ev_idx] == j, pred_ev[h] == j, n_boot=0),
                                "note": "descriptive only (val is the selection set; supports are tiny)"}
        meta["thin_on_eval_splits"] = thin
        # a temperature at the search bound means val could not pin it down (e.g. a head with ~no val signal)
        meta["temperature_at_bound"] = [h for h, t in temps_fitted.items() if t <= 0.051 or t >= 19.9]
        meta["temperatures_fitted"] = temps_fitted
        meta["temperature_fallback_T1"] = temp_fallback
        uids = df["review_uid"].to_numpy().astype(str)  # fixed-width unicode: loads without pickle
        np.savez_compressed(out / "preds.npz", uid_val=uids[va], uid_test=uids[te], amb_test=amb[te],
                            **{f"y_val__{h}": yv[h] for h in C.HEADS}, **{f"y_test__{h}": yt[h] for h in C.HEADS},
                            **{f"logit_val__{h}": lv[h] for h in C.HEADS},
                            **{f"logit_test__{h}": lt[h] for h in C.HEADS})
        if not a.no_save_model:
            cfg = {"a6_version": C.A6_VERSION, "encoder": a.encoder, "encoder_source": src,
                   "encoder_config": model.encoder.config.to_dict(), "pool": a.pool, "dropout": a.dropout,
                   "max_len": a.max_len, "meta": not a.no_meta, "meta_template": C.META_TEMPLATE, "app_ar": C.APP_AR,
                   "heads": space.native, "train_merge": space.train_merge, "eval_merge": space.eval_merge,
                   "thin": space.thin, "temperatures": temps, "schema_version": space.schema_version,
                   "seed": a.seed, "best_epoch": int(best_ep), "val_headline": meta["val"]["headline"],
                   "test_headline": meta["test"]["headline"], "run": out.name, "random_init": a.random_init}
            saved = C.save_model(model, tok, out / "model", cfg)
            meta["model_sha256"] = saved["weights_sha256"]
        print(f"[{out.name}] best ep {best_ep} | val {meta['val']['headline']:.4f} | test {meta['test']['headline']:.4f}"
              f" CI {meta['test'].get('headline_ci')} | T " + " ".join(f"{h[:2]}={t:.2f}" for h, t in temps.items())
              + (f" | T=1 fallback: {','.join(h[:3] for h in temp_fallback)}" if temp_fallback else ""), flush=True)
    meta["timing"] = {"load_s": t_load, "train_s": t_train, "total_s": time.time() - t_start,
                      "peak_gpu_mb": int(torch.cuda.max_memory_allocated() // 2 ** 20) if dev.type == "cuda" else None}
    C.jdump(C.clean_nan(meta), out / "metrics.json")
    print(f"[{out.name}] done in {meta['timing']['total_s']:.1f}s", flush=True)


if __name__ == "__main__":
    main()
