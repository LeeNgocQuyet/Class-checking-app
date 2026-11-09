import re


TOKEN_PATTERN = r'(?u)\b[^\W\d_][\w-]*\b'
TOKEN_RE = re.compile(TOKEN_PATTERN)
TERM_CHAR = re.compile(r'[\wÀ-ỹ\s-]', flags=re.UNICODE)
URL_RE = re.compile(r'\b(?:https?://|www\.)[^\s<>]+', flags=re.IGNORECASE)

# Language stopwords reused from the existing document notebook.
VI_STOPWORDS = {'và', 'là', 'của', 'trong', 'cho', 'với', 'các', 'những', 'một',
                'được', 'khi', 'thì', 'đó', 'này', 'từ', 'về', 'trên', 'dưới',
                'như', 'đã', 'sẽ', 'chúng', 'ta', 'bạn', 'ấy', 'số', 'có', 'không',
                'để', 'cũng', 'làm', 'theo', 'hay', 'hoặc'}


def normalize_for_terms(text: str) -> str:
    text = URL_RE.sub(' ', text)
    text = text.replace('’', '').replace("'", '')
    text = re.sub(r'[^\wÀ-ỹ\s-]', ' ', text, flags=re.UNICODE)
    return re.sub(r'\s+', ' ', text).strip().lower()


def source_tokens(text: str) -> list[tuple[str, int, int]]:
    text = URL_RE.sub(lambda match: ' ' * len(match.group()), text)
    characters = []
    positions = []
    for index, char in enumerate(text):
        if char in {"'", '’'}:
            continue
        normalized = char.lower() if TERM_CHAR.fullmatch(char) else ' '
        characters.extend(normalized)
        positions.extend([index] * len(normalized))
    normalized_text = ''.join(characters)
    return [(match.group(), positions[match.start()], positions[match.end() - 1] + 1)
            for match in TOKEN_RE.finditer(normalized_text)]


def observed_acronyms(texts: list[str]) -> set[str]:
    return {term for text in texts for term, start, end in source_tokens(text)
            if 2 <= len(text[start:end]) <= 4 and text[start:end].isalpha() and text[start:end].isupper()}


def valid_term(term: str, stopwords: set[str], acronyms: set[str]) -> bool:
    parts = term.split()
    if not 1 <= len(parts) <= 4 or len(term) > 75:
        return False
    if len(term) < 5 and term not in acronyms:
        return False
    if parts[0] in stopwords or parts[-1] in stopwords:
        return False
    return any(char.isalpha() for char in term)
