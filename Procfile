web: gunicorn --workers=1 --threads=8 --timeout=120 --bind=0.0.0.0:8000 caleidowiki.wsgi:app
fetch-model: python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/LaBSE')"
