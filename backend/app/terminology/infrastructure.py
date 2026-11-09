from importlib.metadata import version
from pathlib import Path
import time

from ..checkpoints import fingerprint
from ..preprocessing.domain import PreprocessingError
from .checkpoint import verify_checkpoint
from .domain import CandidateScores
from .text import TOKEN_PATTERN, VI_STOPWORDS, normalize_for_terms, observed_acronyms, valid_term


class TfidfBaseline:
    def __init__(self):
        from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
        self.stopwords = set(ENGLISH_STOP_WORDS) | VI_STOPWORDS
        self.identity = {'method': 'tfidf', 'version': 2, 'sklearn': version('scikit-learn'),
                         'ngram_range': [1, 4], 'max_df': 0.90, 'min_df': 1,
                         'sublinear_tf': True, 'max_features': 25000,
                         'token_pattern': TOKEN_PATTERN, 'stopwords_hash': fingerprint(sorted(self.stopwords)),
                         'acronyms': 'observed uppercase source tokens with 2-4 letters',
                         'url_policy': 'remove HTTP/HTTPS and www URLs before candidate creation',
                         'single_unit_max_df': 1.0}

    def prepare(self, texts: list[str]) -> tuple[list[str], list[CandidateScores]]:
        from sklearn.feature_extraction.text import TfidfVectorizer
        acronyms = observed_acronyms(texts)
        vectorizer = TfidfVectorizer(ngram_range=(1, 4), lowercase=False, min_df=1,
                                    max_df=0.90 if len(texts) > 1 else 1.0,
                                    token_pattern=TOKEN_PATTERN, sublinear_tf=True, max_features=25000)
        try:
            matrix = vectorizer.fit_transform([normalize_for_terms(text) for text in texts]).tocsc()
        except ValueError as exc:
            raise PreprocessingError('TERM_CANDIDATES_EMPTY', 'Không tạo được ứng viên từ văn bản đủ điều kiện.') from exc
        candidates, scores = [], []
        for index, term in enumerate(vectorizer.get_feature_names_out()):
            if valid_term(term, self.stopwords, acronyms):
                column = matrix[:, index].tocoo()
                candidates.append(str(term))
                scores.append(CandidateScores(str(term), dict(zip(column.row.tolist(), column.data.tolist()))))
        if not candidates:
            raise PreprocessingError('TERM_CANDIDATES_EMPTY', 'Bộ lọc chưa có thuật ngữ sử dụng được từ nguồn này.')
        return candidates, scores


class KeyBertRanker:
    def __init__(self, checkpoint: Path, device: str = 'cpu'):
        import torch
        from keybert import KeyBERT
        from sentence_transformers import SentenceTransformer
        manifest = verify_checkpoint(checkpoint)
        started = time.perf_counter()
        self.encoder = SentenceTransformer(str(checkpoint.resolve()), device=device,
                                          local_files_only=True, trust_remote_code=False, token=False)
        self.model = KeyBERT(model=self.encoder)
        self.load_seconds = time.perf_counter() - started
        self.identity = {'method': 'keybert', 'version': 2, 'model_id': manifest['model_id'],
                         'revision': manifest['revision'], 'checkpoint_hash': fingerprint(manifest),
                         'device': device, 'dtype': str(next(self.encoder.parameters()).dtype),
                         'max_seq_length': self.encoder.max_seq_length,
                         'document_pooling': 'token-weighted mean of complete non-overlapping token windows',
                         'keybert': version('keybert'), 'sentence_transformers': version('sentence-transformers'),
                         'transformers': version('transformers'), 'torch': torch.__version__,
                         'torch_threads': torch.get_num_threads()}

    def rank(self, texts: list[str], candidates: list[str]) -> tuple[list[CandidateScores], dict]:
        import numpy as np
        from sklearn.feature_extraction.text import CountVectorizer
        normalized = [normalize_for_terms(text) for text in texts]
        tokenizer = self.encoder.tokenizer
        limit = self.encoder.max_seq_length - tokenizer.num_special_tokens_to_add(pair=False)
        windows, ranges = [], []
        for text in normalized:
            tokens = tokenizer(text, add_special_tokens=False, truncation=False, verbose=False)['input_ids']
            first = len(windows)
            weights = []
            for start in range(0, len(tokens), limit):
                part = tokens[start:start + limit]
                windows.append(tokenizer.decode(part, skip_special_tokens=True))
                weights.append(len(part))
            if not weights:
                raise PreprocessingError('EMBEDDING_INPUT_EMPTY', 'Một đơn vị không có token để tạo embeddings.')
            ranges.append((first, len(windows), weights))
        embedded = self.encoder.encode(windows, normalize_embeddings=True, convert_to_numpy=True,
                                       batch_size=32, show_progress_bar=False)
        document_vectors = []
        for first, end, weights in ranges:
            vector = np.average(embedded[first:end], axis=0, weights=weights)
            norm = np.linalg.norm(vector)
            if not np.isfinite(norm) or norm <= 0:
                raise PreprocessingError('EMBEDDING_INVALID', 'Embeddings tài liệu không hợp lệ.')
            document_vectors.append(vector / norm)
        word_vectors = self.encoder.encode(candidates, normalize_embeddings=True, convert_to_numpy=True,
                                           batch_size=64, show_progress_bar=False)
        if not np.isfinite(word_vectors).all():
            raise PreprocessingError('EMBEDDING_INVALID', 'Embeddings ứng viên không hợp lệ.')
        vectorizer = CountVectorizer(ngram_range=(1, 4), lowercase=False,
                                     token_pattern=TOKEN_PATTERN, vocabulary=candidates)
        ranked = self.model.extract_keywords(normalized, vectorizer=vectorizer,
                    doc_embeddings=np.asarray(document_vectors), word_embeddings=word_vectors,
                    top_n=len(candidates), use_mmr=False, use_maxsum=False)
        if len(texts) == 1:
            ranked = [ranked]
        by_term = {term: {} for term in candidates}
        for unit_index, keywords in enumerate(ranked):
            for term, score in keywords:
                if term not in by_term or not np.isfinite(score):
                    raise PreprocessingError('KEYBERT_INVALID', 'KeyBERT trả về ứng viên hoặc điểm không hợp lệ.')
                by_term[term][unit_index] = float(score)
        scores = [CandidateScores(term, unit_scores) for term, unit_scores in by_term.items() if unit_scores]
        return scores, {'model_load_seconds': self.load_seconds, 'token_windows': len(windows),
                        'units': len(texts), 'max_seq_length': self.encoder.max_seq_length}
