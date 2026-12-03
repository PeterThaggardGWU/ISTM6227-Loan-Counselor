cd lender_match
python -m venv .venv
source .venv/Scripts/activate 2>/dev/null || source .venv/bin/activate   # Windows (Git Bash), else macOS/Linux
pip install -r requirements.txt
pip install lightgbm==4.6.0 scikit-learn==1.8.0   # the versions the pickled models were saved with
python main.py                                    # check http://localhost:8000/health, then Ctrl+C
# macOS: if main.py segfaults on startup, load LightGBM before torch:
#   python -c "import lightgbm, runpy; runpy.run_path('main.py', run_name='__main__')"

cd ../policy
python -m venv .venv
source .venv/Scripts/activate 2>/dev/null || source .venv/bin/activate   # Windows (Git Bash), else macOS/Linux
pip install -r requirements.in
python fetch_model.py                             # once per machine: the embedding model (~65 MB)
python main.py                                    # check http://localhost:8002/health, then Ctrl+C
