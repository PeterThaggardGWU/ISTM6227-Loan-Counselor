cd lender_match
python -m venv .venv
source .venv/Scripts/activate
pip install -r requirements.txt
pip install lightgbm==4.6.0 scikit-learn==1.8.0   # the versions the pickled models were saved with
python main.py                                    # check http://localhost:8000/health, then Ctrl+C

cd ../policy
python -m venv .venv
source .venv/Scripts/activate
pip install -r requirements.in
python fetch_model.py                             # once per machine: the embedding model (~65 MB)
python main.py                                    # check http://localhost:8002/health, then Ctrl+C
