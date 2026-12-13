# similarity: k-gram length in tokens and winnowing window (as in MOSS)
K = 5
W = 4
# share of common fingerprints for "similar to a classmate's work"
PEER_SIMILAR = 0.8
# share of common fingerprints for "similar to a neural network answer", counted after
# taking away the base (the reference and code most works share): honest demo works
# reach 0.32 against an AI-like solution then, a verbatim copy stays at 1.0
AI_SIMILAR = 0.8
# after taking away the base both solutions keep at least this many fingerprints,
# or the match says nothing
AI_MIN_DISTINCT = 10
# the base: fingerprints found in at least this share of a task's works, when there
# are at least COMMON_MIN_WORKS of them (reading input, printing the answer)
COMMON_SHARE = 0.5
COMMON_MIN_WORKS = 5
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
# the student's hand: fewer past works than this show no habits
STYLE_MIN_PAST = 3
# a work shorter than this many code tokens (comments not counted) shows no habits: the
# sum of two numbers takes 18-30 of them, the shortest real solution of the bench 39
STYLE_MIN_TOKENS = 35
# the distance this share of the course's past works keep to their author's others
STYLE_QUANTILE = 0.95
# distances the percentile is taken over: with fewer it is an accidental work or two
STYLE_MIN_SAMPLE = 40
