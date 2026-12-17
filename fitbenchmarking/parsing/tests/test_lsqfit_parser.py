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

from fitbenchmarking.parsing.fitting_problem import FittingProblem
from fitbenchmarking.parsing.lsqfit_parser import LsqfitParser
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
        self.parser.options = Options()
        self.parser._prior = None
        self.names = ["param_1", "param_2"]

    @patch("fitbenchmarking.parsing.lsqfit_parser.np.loadtxt")
    def test_parse_covariance_returns_array_when_entry_present(
        self, mock_loadtxt
    ):
        """
        Test that _parse_covariance loads and returns the array from the path
        given by the covariance_file entry, resolved relative to the problem
        definition file's directory.
        """
        cov_entry = "data_files/cov.txt"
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
        self, _mock_parent, mock_parse_cov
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

    def test_parse_prior_returns_none_when_entry_absent(self):
        """
        Test that _parse_prior returns None when there is no prior entry.
        """
        self.parser._entries = {}
        self.assertIsNone(self.parser._parse_prior(self.names))

    @parameterized.expand(
        [
            (
                "param_1=1.0+-0.5,param_2=-2.0+-4.0",
                ["param_1", "param_2"],
                [1.0, -2.0],
                [0.5, 4.0],
            ),
            ("param_1=1e-3+-2e+1", ["param_1"], [1e-3], [20.0]),
        ]
    )
    def test_parse_prior_values(self, entry, names, means, sdevs):
        """
        Test that names, means and standard deviations are parsed.
        """
        self.parser._entries = {"prior": entry}
        prior = self.parser._parse_prior(self.names)
        self.assertEqual(prior["names"], names)
        np.testing.assert_allclose(prior["mean"], means)
        np.testing.assert_allclose(prior["sdev"], sdevs)

    @parameterized.expand(
        [
            ({"prior": "param_1=1.0"},),
            ({"prior": "param_1=1.0+-0.5,param_1=2.0+-0.5"},),
            ({"prior": "param_1=a+-0.5"},),
            ({"prior": "param_1=1.0+-0"},),
            ({"prior": ","},),
            ({"prior": "param_1=1.0+-0.5", "jac": "module=jac,dense_func=j"},),
            (
                {
                    "prior": "param_1=1.0+-0.5",
                    "fit_ranges": "{'x': [1.0, 3.0]}",
                },
            ),
        ]
    )
    def test_parse_prior_raises_for_invalid_entry(self, entries):
        """
        Test that malformed, inconsistent, or incompatible prior entries raise
        a ParsingError.
        """
        self.parser._entries = entries
        with self.assertRaises(ParsingError):
            self.parser._parse_prior(self.names)

    def test_parse_prior_raises_for_fixed_parameter(self):
        """
        Test that a prior on a fixed parameter is rejected.
        """
        self.parser._entries = {"prior": "param_2=1.0+-0.5"}
        with self.assertRaises(ParsingError):
            self.parser._parse_prior(["param_1"])

    @patch(
        "fitbenchmarking.parsing.fitbenchmark_parser.FitbenchmarkParser"
        "._set_data_points"
    )
    def test_set_data_points_appends_priors(self, _mock_set_data_points):
        """
        Test that the prior means, standard deviations and placeholder x
        values are appended to the data arrays after the parent sets them.
        """
        fp = self.parser.fitting_problem
        fp.data_x = np.array([1.0, 2.0, 3.0])
        fp.data_y = np.array([4.0, 5.0, 6.0])
        fp.data_e = np.array([0.1, 0.2, 0.3])
        self.parser._prior = {
            "names": ["p1"],
            "mean": np.array([7.0]),
            "sdev": np.array([0.5]),
        }

        self.parser._set_data_points([], [])
        np.testing.assert_array_equal(fp.data_x, [1.0, 2.0, 3.0, 0.0])
        np.testing.assert_array_equal(fp.data_y, [4.0, 5.0, 6.0, 7.0])
        np.testing.assert_array_equal(fp.data_e, [0.1, 0.2, 0.3, 0.5])

    @patch(
        "fitbenchmarking.parsing.lsqfit_parser.LsqfitParser._parse_covariance"
    )
    @patch(
        "fitbenchmarking.parsing.fitbenchmark_parser.FitbenchmarkParser"
        "._set_additional_info"
    )
    def test_set_additional_info_extends_covariance(
        self, _mock_parent, mock_parse_cov
    ):
        """
        Test that the covariance is extended with a diagonal block of the
        prior variances.
        """
        data_cov = np.array([[2.0, 0.5], [0.5, 1.0]])
        mock_parse_cov.return_value = data_cov
        sdev = np.array([0.5, 3.0])
        self.parser._prior = {
            "names": ["p1", "p2"],
            "mean": np.zeros(2),
            "sdev": sdev,
        }

        self.parser._set_additional_info()

        additional_info = self.parser.fitting_problem.additional_info
        expected = np.zeros((4, 4))
        expected[:2, :2] = data_cov
        expected[2:, 2:] = np.diag(sdev**2)
        np.testing.assert_allclose(additional_info["covariance"], expected)
        self.assertEqual(additional_info["n_extra_points"], 2)

    @patch("importlib.import_module")
    def test_fit_function_with_prior(self, mock_import):
        """
        Test that the function returned by _create_function always strips the
        last len(prior) elements from x, evaluates the model on the remainder,
        and appends the prior parameter values.
        """
        mock_import.return_value.linear = lambda x, a, b: a * x + b
        self.parser._parsed_func = [
            {"module": "dummy/funcs", "func": "linear", "a": 1.0, "b": 2.0}
        ]
        self.parser._entries = {"prior": "a=1.0+-0.5"}
        self.parser._prior = None

        func = self.parser._create_function()

        x_data = np.array([0.5, 1.0, 1.5])
        np.testing.assert_allclose(
            func(np.append(x_data, 0.0), 2.0, 3.0),
            np.append(2.0 * x_data + 3.0, 2.0),
        )
