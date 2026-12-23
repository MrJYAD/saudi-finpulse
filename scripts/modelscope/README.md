# ModelScope mirror

- Studio: https://modelscope.ai/studios/imjyad/saudi-finpulse (sdk streamlit, free CPU)
- Dataset: https://modelscope.ai/datasets/imjyad/saudi-finpulse-stats

The Studio stores large Parquet files as Git LFS pointers. The ModelScope copy of `app.py`
imports `ms_bootstrap` first, which swaps any pointer in `data/` for the real file from the dataset.
The Hugging Face Space does not need this.
