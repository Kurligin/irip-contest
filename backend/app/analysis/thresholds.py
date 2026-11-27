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
# a match with the neural network's solution counts only when both solutions are at
# least this long: on simple tasks every solution looks alike. By demo/works: simple
# tasks (sum, maximum) have a median of 19-25 fingerprints, sorting and search 41-55
AI_MIN_FINGERPRINTS = 40
