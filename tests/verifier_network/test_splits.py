"""Purged, embargoed splits leave no training label that overlaps a test label."""

import numpy as np

from src.verifier_network import leaks, purged_kfold, purged_walk_forward


def test_purged_kfold_has_no_leaks_and_unpurged_split_does():
    for train, test in purged_kfold(500, 5, horizon=20, embargo=10):
        assert leaks(train, test, horizon=20, embargo=10) == []
    for train, test in purged_walk_forward(500, initial=100, step=50, horizon=20):
        assert leaks(train, test, horizon=20, embargo=0) == [] and train.max() < test.min()
    # Sabotage: the same middle fold without purging (every other origin trains) leaks 20-step labels.
    _, test = list(purged_kfold(500, 5, horizon=0, embargo=0))[2]
    train = np.setdiff1d(np.arange(500), test)
    assert leaks(train, test, horizon=20, embargo=10)


def test_purge_covers_labels_after_the_test_block_when_embargo_is_short():
    # Block [0, 20) with horizon 5: origins 20-24 carry labels that share returns with the block's.
    train, test = next(purged_kfold(100, 5, horizon=5, embargo=0))
    assert test.max() == 19 and train.min() == 25
    naive = np.arange(20, 100)
    assert leaks(naive, test, horizon=5, embargo=0) == [20, 21, 22, 23, 24]
    for h, e in ((20, 0), (20, 10), (5, 3), (0, 0)):
        for tr, te in purged_kfold(300, 6, horizon=h, embargo=e):
            assert leaks(tr, te, horizon=h, embargo=e) == []


def test_the_embargo_drops_origins_beyond_the_purge():
    train, test = next(purged_kfold(100, 5, horizon=5, embargo=3))
    assert train.min() == test.max() + 1 + 5 + 3
