import pytest

from book_search.evaluation import agreement


def test_weighted_kappa_is_one_for_perfect_agreement():
    assert agreement.weighted_kappa([0, 1, 2, 3, 3], [0, 1, 2, 3, 3]) == pytest.approx(1.0)


def test_weighted_kappa_with_two_categories_equals_cohens_kappa():
    # 一致率 3/4、偶然の一致 (2*1 + 2*3) / 16 = 1/2 なので、κ = (3/4 - 1/2) / (1 - 1/2) = 1/2
    assert agreement.weighted_kappa([0, 0, 1, 1], [0, 1, 1, 1], categories=2) == pytest.approx(0.5)


def test_weighted_kappa_counts_one_step_off_as_partial_agreement():
    # 0 と 1 のずれは重み 2/3。一致率 (2/3 + 1) / 2 = 5/6
    # 偶然の一致は (w(0,1) + w(0,3) + w(3,1) + w(3,3)) / 4 = (2/3 + 0 + 1/3 + 1) / 4 = 1/2
    assert agreement.weighted_kappa([0, 3], [1, 3]) == pytest.approx((5 / 6 - 1 / 2) / (1 - 1 / 2))


@pytest.mark.parametrize(("a", "b"), [([], []), ([1], [1, 2]), ([2, 2], [2, 2])])
def test_weighted_kappa_rejects_uncomputable_input(a, b):
    with pytest.raises(ValueError):
        agreement.weighted_kappa(a, b)
