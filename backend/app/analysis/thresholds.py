# similarity: k-gram length in tokens and winnowing window (as in MOSS)
K = 5
W = 4
# share of common fingerprints for "similar to a classmate's work"
PEER_SIMILAR = 0.8
# share of common fingerprints for "similar to a neural network answer"
AI_SIMILAR = 0.7
# style signals of generated code
STYLE_COMMENT_RATIO = 0.35
STYLE_LONG_COMMENT_WORDS = 8
STYLE_LONG_COMMENTS_MIN = 3
# hidden characters copied from the task statement do not count: the text around one
# (this many characters besides it, within the line) is found in the statement
STATEMENT_WINDOW = 8
