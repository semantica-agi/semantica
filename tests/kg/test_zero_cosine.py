import numpy as np

from semantica.kg.similarity_calculator import SimilarityCalculator


def test_zero_cosine_with_strict_numpy_errors():
    calculator = SimilarityCalculator()
    vectors = {"empty": [0, 0], "unit": [1, 0]}
    with np.errstate(invalid="raise", divide="raise"):
        assert calculator.batch_similarity(vectors, [0, 0]) == {"empty": 0, "unit": 0}
        assert calculator.batch_similarity(vectors, [1, 0], chunk_size=1) == {"empty": 0, "unit": 1}
        assert calculator.pairwise_similarity(vectors) == {("empty", "unit"): 0}
