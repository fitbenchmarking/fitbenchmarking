"""
This file contains tests for the LsqfitParser class.

It covers the lsqfit-specific behaviour not exercised by the shared
test_parsers framework:
  - _parse_covariance: loading the covariance file whose path is given by
    the ``covariance_file`` entry in the problem definition file, or returning
    None when the entry is absent.
  - _set_additional_info: storing the covariance matrix in
    fitting_problem.additional_info['covariance'].
  - the ``prior`` entry: parsing, validation, and the augmentation of the
    data, model and covariance that makes the priors part of the objective.

Integration tests for parsing, function evaluation, and factory routing
are in test_parsers.py (fixtures in parsing/tests/lsqfit/).
"""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from parameterized import parameterized

from fitbenchmarking.cost_func.whitened_nlls_cost_func import (
    WhitenedNLLSCostFunc,
)
from fitbenchmarking.parsing.fitting_problem import FittingProblem
from fitbenchmarking.parsing.lsqfit_parser import LsqfitParser
from fitbenchmarking.parsing.parser_factory import ParserFactory
from fitbenchmarking.utils.exceptions import ParsingError
from fitbenchmarking.utils.options import Options


class TestLsqfitParser(TestCase):
    """
    Tests the LsqfitParser class.
    """

    @patch.object(LsqfitParser, "__init__", lambda a, b, c: None)
    def setUp(self):
        """
        Set up resources before each test case.
        """
        self.parser = LsqfitParser("test_file.txt", Options())
        self.parser._filename = "test_file.txt"
        self.parser.fitting_problem = FittingProblem(Options())

    @parameterized.expand(
        [
            ("data_files/cov.txt",),
            ("../shared/ASB1M4_av_cov.txt",),
        ]
    )
    @patch("fitbenchmarking.parsing.lsqfit_parser.np.loadtxt")
    def test_parse_covariance_returns_array_when_entry_present(
        self, cov_entry, mock_loadtxt
    ):
        """
        Test that _parse_covariance loads and returns the array from the path
        given by the covariance_file entry, resolved relative to the problem
        definition file's directory.
        """
        mock_loadtxt.return_value = np.eye(3)
        self.parser._entries = {"covariance_file": cov_entry}

        result = self.parser._parse_covariance()

        expected_path = Path("test_file.txt").parent / cov_entry
        mock_loadtxt.assert_called_once_with(expected_path)
        np.testing.assert_array_equal(result, np.eye(3))

    def test_parse_covariance_returns_none_when_entry_absent(self):
        """
        Test that _parse_covariance returns None when covariance_file is not
        in the problem definition.
        """
        self.parser._entries = {}
        result = self.parser._parse_covariance()
        self.assertIsNone(result)

    @patch(
        "fitbenchmarking.parsing.lsqfit_parser.LsqfitParser._parse_covariance"
    )
    @patch(
        "fitbenchmarking.parsing.fitbenchmark_parser.FitbenchmarkParser"
        "._set_additional_info"
    )
    def test_set_additional_info_stores_covariance(
        self, mock_parent_set_additional_info, mock_parse_cov
    ):
        """
        Test that _set_additional_info stores the covariance matrix when
        _parse_covariance returns an array.
        """
        expected_cov = np.eye(3)
        mock_parse_cov.return_value = expected_cov

        self.parser._set_additional_info()

        mock_parent_set_additional_info.assert_called_once()
        mock_parse_cov.assert_called_once_with()
        np.testing.assert_array_equal(
            self.parser.fitting_problem.additional_info["covariance"],
            expected_cov,
        )
        self.assertNotIn(
            "n_extra_points", self.parser.fitting_problem.additional_info
        )

    @patch(
        "fitbenchmarking.parsing.lsqfit_parser.LsqfitParser._parse_covariance"
    )
    @patch(
        "fitbenchmarking.parsing.fitbenchmark_parser.FitbenchmarkParser"
        "._set_additional_info"
    )
    def test_set_additional_info_no_covariance_when_none_returned(
        self, mock_parent_set_additional_info, mock_parse_cov
    ):
        """
        Test that _set_additional_info does not set 'covariance' when
        _parse_covariance returns None.
        """
        mock_parse_cov.return_value = None

        self.parser._set_additional_info()

        self.assertNotIn(
            "covariance", self.parser.fitting_problem.additional_info
        )


class TestLsqfitParserPrior(TestCase):
    """
    Tests the handling of the ``prior`` problem definition entry.
    """

    @patch.object(LsqfitParser, "__init__", lambda a, b, c: None)
    def setUp(self):
        """
        Set up resources before each test case.
        """
        self.parser = LsqfitParser("test_file.txt", Options())
        self.parser._filename = "test_file.txt"
        self.parser.fitting_problem = FittingProblem(Options())
        self.names = ["p1", "p2"]

    def test_parse_prior_returns_none_when_entry_absent(self):
        """
        Test that _parse_prior returns None when there is no prior entry.
        """
        self.parser._entries = {}
        self.assertIsNone(self.parser._parse_prior(self.names))

    @parameterized.expand(
        [
            (
                "p1=1.0+-0.5,p2=-2.0+-4.0",
                ["p1", "p2"],
                [1.0, -2.0],
                [0.5, 4.0],
            ),
            (" p2 = 3 +- 1e-3 ", ["p2"], [3.0], [1e-3]),
            ("p1=1e-3+-2e+1", ["p1"], [1e-3], [20.0]),
        ]
    )
    def test_parse_prior_values(self, entry, names, means, sdevs):
        """
        Test that names, means and standard deviations are parsed, including
        exponents with signs.
        """
        self.parser._entries = {"prior": entry}
        prior = self.parser._parse_prior(self.names)
        self.assertEqual(prior["names"], names)
        np.testing.assert_allclose(prior["mean"], means)
        np.testing.assert_allclose(prior["sdev"], sdevs)

    @parameterized.expand(
        [
            ("p1=1.0",),
            ("p1=1.0+-",),
            ("p1:1.0+-0.5",),
            ("p3=1.0+-0.5",),
            ("p1=1.0+-0.5,p1=2.0+-0.5",),
            ("p1=a+-0.5",),
            ("p1=1.0+-0",),
            ("p1=1.0+--0.5",),
            ("p1=nan+-0.5",),
            ("p1=1.0+-inf",),
            (",",),
        ]
    )
    def test_parse_prior_raises_for_invalid_entry(self, entry):
        """
        Test that malformed or inconsistent priors raise a ParsingError.
        """
        self.parser._entries = {"prior": entry}
        with self.assertRaises(ParsingError):
            self.parser._parse_prior(self.names)

    def test_parse_prior_raises_for_fixed_parameter(self):
        """
        Test that a prior on a fixed parameter is rejected, since fixed
        parameters are not in the list of free parameters.
        """
        self.parser._entries = {"prior": "p2=1.0+-0.5"}
        with self.assertRaises(ParsingError):
            self.parser._parse_prior(["p1"])

    @parameterized.expand(
        [
            ({"jac": "module=jac,dense_func=j"},),
            ({"fit_ranges": "{'x': [1.0, 3.0]}"},),
        ]
    )
    def test_parse_prior_raises_for_incompatible_entries(self, extra):
        """
        Test that a prior cannot be combined with an analytic Jacobian or
        with fit ranges.
        """
        self.parser._entries = {"prior": "p1=1.0+-0.5", **extra}
        with self.assertRaises(ParsingError):
            self.parser._parse_prior(self.names)

    @patch(
        "fitbenchmarking.parsing.fitbenchmark_parser.FitbenchmarkParser"
        "._set_data_points"
    )
    def test_set_data_points_appends_priors(self, mock_set_data_points):
        """
        Test that the prior means, standard deviations and placeholder x
        values are appended to the data.
        """

        def set_data(data_points, fit_ranges):
            fp = self.parser.fitting_problem
            fp.data_x = np.array([1.0, 2.0, 3.0])
            fp.data_y = np.array([4.0, 5.0, 6.0])
            fp.data_e = np.array([0.1, 0.2, 0.3])

        mock_set_data_points.side_effect = set_data
        self.parser._prior = {
            "names": ["p1"],
            "mean": np.array([7.0]),
            "sdev": np.array([0.5]),
        }

        self.parser._set_data_points([], [])

        fp = self.parser.fitting_problem
        np.testing.assert_array_equal(fp.data_x, [1.0, 2.0, 3.0, 0.0])
        np.testing.assert_array_equal(fp.data_y, [4.0, 5.0, 6.0, 7.0])
        np.testing.assert_array_equal(fp.data_e, [0.1, 0.2, 0.3, 0.5])
        self.assertEqual(self.parser._prior["n_data"], 3)

    @patch(
        "fitbenchmarking.parsing.lsqfit_parser.LsqfitParser._parse_covariance"
    )
    @patch(
        "fitbenchmarking.parsing.fitbenchmark_parser.FitbenchmarkParser"
        "._set_additional_info"
    )
    def test_set_additional_info_extends_covariance(
        self, mock_parent_set_additional_info, mock_parse_cov
    ):
        """
        Test that the covariance is extended with a diagonal block of the
        prior variances.
        """
        data_cov = np.array([[2.0, 0.5], [0.5, 1.0]])
        mock_parse_cov.return_value = data_cov
        self.parser._prior = {
            "names": ["p1", "p2"],
            "mean": np.zeros(2),
            "sdev": np.array([0.5, 3.0]),
        }

        self.parser._set_additional_info()

        expected = np.zeros((4, 4))
        expected[:2, :2] = data_cov
        expected[2, 2] = 0.25
        expected[3, 3] = 9.0
        np.testing.assert_allclose(
            self.parser.fitting_problem.additional_info["covariance"],
            expected,
        )
        self.assertEqual(
            self.parser.fitting_problem.additional_info["n_extra_points"], 2
        )


class TestLsqfitParserPriorProblem(TestCase):
    """
    Tests problems parsed from files containing a ``prior`` entry.
    """

    X = np.array([0.5, 1.0, 1.5, 2.0, 2.5])
    Y = np.array([33.5, 1.0, 0.1, -2.0, 0.0])

    @staticmethod
    def _parse(name):
        path = str(Path(__file__).parent / "lsqfit" / name)
        parser = ParserFactory.create_parser(path)
        with parser(path, Options()) as p:
            return p.parse()

    def test_data_and_model_are_augmented(self):
        """
        Test that the prior is appended to the data and that the model
        returns the free parameters after the model values.
        """
        problem = self._parse("with_prior.txt")

        np.testing.assert_allclose(problem.data_x[:-2], self.X)
        np.testing.assert_allclose(problem.data_y[:-2], self.Y)
        np.testing.assert_allclose(problem.data_y[-2:], [1.0, -2.0])
        self.assertEqual(len(problem.data_x), len(problem.data_y))

        params = [2.0, 3.0]
        expected = np.concatenate([2.0 * self.X + 3.0, params])
        np.testing.assert_allclose(problem.eval_model(params=params), expected)

    def test_model_unchanged_for_other_x(self):
        """
        Test that evaluating the model on x values that are not the problem's
        data (e.g. for plotting) gives the plain model values, even when
        there are as many points as the augmented data.
        """
        problem = self._parse("with_prior.txt")
        x = np.linspace(1, 2, 7)
        np.testing.assert_allclose(
            problem.eval_model(params=[2.0, 3.0], x=x), 2.0 * x + 3.0
        )

    def test_whitened_cost_is_data_chi2_plus_prior_chi2(self):
        """
        Test that the whitened cost equals the data chi-squared plus the sum
        of squared prior deviations, with correlated data and a fixed
        parameter.
        """
        problem = self._parse("with_prior_cov.txt")
        cov = np.loadtxt(
            Path(__file__).parent / "lsqfit" / "data_files" / "basic_cov.txt"
        )
        self.assertEqual(problem.additional_info["covariance"].shape, (6, 6))

        cost_func = WhitenedNLLSCostFunc(problem)
        cost_func.validate_problem()

        p1 = 2.0
        # p2 is fixed at its starting value of 1.0
        resid = self.Y - (p1 * self.X + 1.0)
        expected = (
            resid @ np.linalg.solve(cov, resid) + ((p1 - 1.0) / 0.5) ** 2
        )
        r = cost_func.eval_r([p1])
        np.testing.assert_allclose(r @ r, expected)

    def test_unconstrained_parameter_is_not_in_prior(self):
        """
        Test that only parameters with a prior contribute extra data points.
        """
        problem = self._parse("with_prior_cov.txt")
        self.assertEqual(len(problem.data_y), 6)
        np.testing.assert_allclose(
            problem.eval_model(params=[2.0])[-1:], [2.0]
        )
