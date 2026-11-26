from datetime import timedelta

# Chessable's published approximate MoveTrainer ladder, applied to whole lines.
# Months are represented as fixed 30-day intervals.
REVIEW_INTERVALS = (
    timedelta(hours=4), timedelta(days=1), timedelta(days=3), timedelta(days=7),
    timedelta(days=14), timedelta(days=30), timedelta(days=90), timedelta(days=180),
)


def next_review_level(level, failed):
    return 1 if failed else min(max(0, level) + 1, len(REVIEW_INTERVALS))
