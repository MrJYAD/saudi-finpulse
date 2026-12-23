# Decision 01: UI framework, language, X format (2026-12-22)

## Outcome
- **UPDATE (same day): Jyad confirmed HF PRO (isPro=True after re-check; the first check returned a cached False). Framework is now STREAMLIT via a Docker Space (sdk: docker, app_port: 8501, non-root UID 1000), as Google recommended.** The Gradio fallback below is superseded.
- **Framework: Gradio (free)** for now. Google preferred Streamlit, BUT HF retired the native Streamlit SDK on 2025-04-30, and Streamlit now needs a Docker Space, which on a personal account reportedly requires **HF PRO (/mo)**. Checked: Jyad's account is NOT PRO. Spending money is Jyad's call, so we default to Gradio (native, free, private Space OK) and offer PRO as an option. A9 builds with gr.Tabs + Plotly + a gr.Code SQL drawer + download buttons, plus light RTL CSS.
- **Language:** app UI English-first with Arabic labels/review terms; HF write-ups in English with an Arabic executive summary; X = **separate English thread + separate Arabic post** (not mixed).
- Draft X hooks saved below (Release 1).

## Google answer 1 (verbatim)

Question 1: Streamlit vs. Gradio
[Highlight start]
Pick: Streamlit.
[Highlight end]
 For a 4-tab analytical dashboard with Plotly charts, SQL/CSV drawers, and precomputed Parquet/DuckDB queries, Streamlit is the cleaner fit than Gradio (which is still primarily geared toward ML demos and input/output pipelines).
Multi-tab dashboards & recruiter polish: Native tabs, data grids, expanders ("View SQL"), and download buttons feel like an analytics workbench out of the box, whereas Gradio takes more CSS/layout wrangling to stop looking like a model playground.
RTL Arabic support: Neither framework has effortless, zero-quirk RTL across every widget, so expect light CSS overrides (dir="rtl", Arabic font faces) for headers/tables either way. In Plotly, handle RTL/shaping deliberately on Sankey nodes, annotations, and fan-chart legends rather than relying on framework defaults.
Startup speed & memory on Spaces: Both work well when you keep heavy ML libraries out of requirements.txt and cache DuckDB/Parquet reads (@st.cache_resource / @st.cache_data). Note a Hugging Face platform caveat from the Hugging Face Spaces Overview: CPU Basic is listed as free with 16 GB RAM / 2 vCPU, while compute-backed Spaces (Gradio/Docker) note paid-plan creation requirements in current docs—verify your exact SDK/tier limits when creating the Space.
Private Space support: Visibility controls are managed at the Hub Space level (public, protected, private) rather than being a Streamlit-vs.-Gradio advantage; check Hugging Face Spaces Overview for whether private/protected requires PRO or Team/Enterprise.⁠
Hugging Face
Question 2: Language Strategy (Saudi Banking & Fintech on X)
Use a split bilingual strategy—optimize each surface for how Saudi hiring managers, quant/BI analysts, and X timelines actually consume it:
App UI — English-first with Arabic data/labels (and a quick toggle if easy): Core Saudi banking/fintech hiring managers, risk/analytics leads, and analysts routinely work in English (SQL, Sankey/bridge terms, SAMA POS metrics, calibration notes), while keeping Arabic review text, merchant/app labels, and RTL chart annotations authentic.
Hugging Face write-ups — English (with an Arabic executive summary): Makes the methodology, calendar/Hijri adjustments, and SQL logic easy to skim and cite for technical reviewers, while a short Arabic TL;DR lowers friction for non-technical stakeholders.
X posts — Bilingual threads (English primary + concise Arabic hook/summary, or two native posts): English captures broader fintech/quant replies and reposts; a tight Saudi/MSA Arabic summary (plus 1–2 chart screenshots) drives local shares among product and growth teams in Riyadh and Jeddah.
To tailor the architecture and launch copy, share:
Target roles (e.g., data scientist, BI/analytics engineer, product analyst) so I can weight SQL vs. modeling emphasis
Data sensitivity (public SAMA/app-store aggregates vs. proprietary prompts) to decide public vs. private Space setup
Preferred X format (single thread vs. separate EN/AR posts) so I can draft the opening hook
Hugging Face
Spaces Overview
Each Spaces environment is limited to 16GB RAM, 2 CPU cores and 50GB of (not persistent) disk space by default. Static Spaces are ...
Skip to previous prompt
AI Mode response is ready

## Google answer 2 (verbatim)

X Format Decision
Pick: Separate English and Arabic posts (not one mixed thread).
Why: On X, mixing English and Arabic inside a single thread breaks reading direction on mobile, splits algorithmic distribution across language graphs, and feels cluttered when recruiters skim.
How to run it: Post the primary English analytical thread first (with SQL/chart visuals, tagging the Space and methodology), then publish a standalone Arabic post (or quote-repost) tailored to Saudi fintech/product leads in Riyadh and Jeddah with the main Sankey/leaderboard screenshot.
1) Streamlit on Hugging Face Spaces (2025–2026)
Streamlit is no longer a built-in Space SDK—you must deploy it via the Docker SDK. Hugging Face retired the native Streamlit option in April 2025 and now routes Streamlit apps through Docker templates.⁠
Hugging Face
 
+1
Creation steps: Create a new Space, choose Docker as the SDK (selecting the Streamlit starter template if shown), and push a README.md, Dockerfile, requirements.txt, and your app script.
Required README.md YAML metadata: Set the SDK to docker and match app_port to Streamlit's port (8501):
yaml
---
title: Saudi Fintech Radar
sdk: docker
app_port: 8501
---

Use code with caution.
Dockerfile essentials: Run your container as a non-root user (UID 1000) per Docker Spaces docs, install streamlit, duckdb, and plotly, and launch with --server.port=8501 --server.address=0.0.0.0.⁠
Hugging Face
 
+3
2) Free Account Limits: Private Datasets vs. Private Spaces
Private datasets — Yes (free): A free Hub account includes 100 GB of private repository storage, so you can store your private raw-review dataset at no cost (note that the web Dataset Viewer UI for private datasets requires a paid plan, though programmatic/local access works fine).⁠
Hugging Face
 
+1
Docker/Streamlit Spaces — Paid plan required: While CPU Basic hardware itself has no hourly fee, creating a Docker Space (which Streamlit now requires) on a personal account requires Hugging Face PRO ($9/month).⁠
Fastero
Workaround if staying strictly on $0: Develop locally, keep your private review data in a free private HF dataset, and if you want zero hosting cost for the app, either test UI layout in a free ZeroGPU Gradio Space or upgrade to PRO ($9/month) during your active job-search window so you get private Docker Spaces plus Dev Mode. 
3) Opening X Hooks (Release 1: Saudi Banking & Fintech Churn Radar)
English Hook:
Most Saudi fintech apps don't lose users over fees—they lose them at OTP, KYC, and failed transfers.
I mapped public app reviews across ~18 Saudi banks & wallets into a SQL-backed churn radar (with Sankey migration flows & complaint leaderboards).
Here’s what actually drives users to switch 👇
Arabic Hook:
أغلب تطبيقات التقنية المالية والبنوك في السعودية ما تخسر عملاءها بسبب الرسوم—تخسرهم عند تعليق التحويل، أو رمز التحقق، أو تحديث الهوية.
حلّلت تقييمات ~18 بنك ومحفظة رقمية في السعودية وبنيت رادار تفاعلي يرصد أسباب انتقال العملاء ومسارات التحول بين التطبيقات (مع كود SQL لكل رسم).
أبرز النتائج في الثريد 👇
If you'd like, I can:
Generate a minimal, working Dockerfile tuned for fast DuckDB + Streamlit cold starts on Spaces
Refine the Arabic copy into a more formal corporate tone vs. conversational Saudi fintech X style
Help design the 4-tab information architecture so SQL queries and CSV exports stay clean for hiring managers
Let me know which one you want next.
+6
منصة صبّار
Data Analyst Job Description in Saudi Arabia: Duties, Skills ...
Dec 7, 2026 — Data Analyst Job Description in Saudi Arabia: Duties, Skills, KPIs and Salary. Last updated: December 2026. In short: A data analy...
Fastero
Hugging Face Spaces: What Is Free, What Costs Money, and GPUs ...
Dec 13, 2026 — Yes, as a Docker Space: Hugging Face deprecated its built-in Streamlit SDK on 30 April 2025. On a personal account, creating a Doc...
Hugging Face
Streamlit Spaces - Hugging Face
The option to use Streamlit as the default built-in SDK for Spaces is deprecated. If you wish to deploy a Space with Streamlit, pl...
Show all
Skip to previous prompt
AI Mode response is ready
