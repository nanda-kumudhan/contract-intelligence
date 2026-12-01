from unittest import TestCase
from contract_intelligence.evaluation import retrieval_metrics, evaluate_suppliers


class EvaluationTests(TestCase):
    def test_known_ranking_metrics_and_incomplete_recall(self):
        recall, mrr = retrieval_metrics(['x', 'a', 'b'], ['a', 'missing'])
        self.assertEqual(recall, .5)
        self.assertEqual(mrr, .5)
        self.assertEqual(retrieval_metrics([], ['a']), (0, 0))
        with self.assertRaises(ValueError):
            retrieval_metrics(['a'], [])

    def test_synthetic_evaluation_reports_abstention_and_scope(self):
        result = evaluate_suppliers()
        self.assertEqual(result['cases'], 100)
        self.assertEqual(result['precision'], 1)
        self.assertEqual(result['recall'], .5)
        self.assertEqual(result['automatic_association_coverage'], .25)
        self.assertEqual(result['review_candidates'], 25)
        self.assertEqual(result['abstained'], 50)
        self.assertIn('synthetic', result['label_provenance'])
