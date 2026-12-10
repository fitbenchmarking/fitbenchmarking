"""
Tests for FitBenchmarking object
"""

import copy
import inspect
import os
import textwrap
import unittest
from itertools import product
from statistics import StatisticsError
from typing import TYPE_CHECKING
from unittest.mock import patch

import numpy as np
from parameterized import parameterized

from fitbenchmarking import test_files
from fitbenchmarking.controllers.scipy_controller import ScipyController
from fitbenchmarking.cost_func.nlls_base_cost_func import BaseNLLSCostFunc
from fitbenchmarking.cost_func.nlls_cost_func import NLLSCostFunc
from fitbenchmarking.cost_func.whitened_nlls_cost_func import (
    WhitenedNLLSCostFunc,
)
from fitbenchmarking.hessian.analytic_hessian import (
    Analytic as AnalyticHessian,
)
from fitbenchmarking.jacobian.scipy_jacobian import Scipy
from fitbenchmarking.parsing.fitting_problem import FittingProblem
from fitbenchmarking.parsing.parser_factory import parse_problem_file
from fitbenchmarking.utils.fitbm_result import FittingResult
from fitbenchmarking.utils.log import get_logger
from fitbenchmarking.utils.options import Options

if TYPE_CHECKING:
    from fitbenchmarking.parsing.fitting_problem import FittingProblem

LOGGER = get_logger()


class FitbmResultTests(unittest.TestCase):
    """
    Tests for FitBenchmarking results object
    """

    def setUp(self):
        """
        Setting up FitBenchmarking results object
        """
        self.options = Options()
        test_files_dir = os.path.dirname(inspect.getfile(test_files))
        problem_dir = os.path.join(test_files_dir, "cubic.dat")

        self.problem: FittingProblem = parse_problem_file(
            problem_dir, self.options
        )[0]
        self.problem.correct_data()

        cost_func = NLLSCostFunc(self.problem)

        controller = ScipyController(cost_func=cost_func)
        controller.flag = 0
        controller.minimizer = "Newton-CG"
        controller.initial_params = np.array([0, 0, 0, 0])
        controller.final_params = np.array([1, 3, 4, 4])
        controller.parameter_set = 0

        jac = Scipy(problem=self.problem)
        jac.method = "2-point"
        cost_func.jacobian = jac

        hess = AnalyticHessian(self.problem, jac)
        cost_func.hessian = hess
        self.controller = controller

        self.accuracy = 10
        self.runtime = 0.01
        self.runtimes = [0.005, 0.015, 0.01]
        self.energy = 0.001
        self.result = FittingResult(
            controller=controller,
            accuracy=self.accuracy,
            runtimes=self.runtimes,
            energy=self.energy,
        )

        self.min_accuracy = 0.1
        self.result.min_accuracy = self.min_accuracy
        self.min_runtime = 1
        self.result.min_runtime = self.min_runtime

    def test_fitting_result_str(self):
        """
        Test that the fitting result can be printed as a readable string.
        """
        expected = textwrap.dedent("""\
            +=======================================+
            | FittingResult                         |
            +=======================================+
            | Cost Function  | NLLSCostFunc         |
            +---------------------------------------+
            | Problem        | cubic                |
            +---------------------------------------+
            | Software       | scipy                |
            +---------------------------------------+
            | Minimizer      | Newton-CG            |
            +---------------------------------------+
            | Jacobian       | scipy 2-point        |
            +---------------------------------------+
            | Hessian        | analytic             |
            +---------------------------------------+
            | Accuracy       | 10                   |
            +---------------------------------------+
            | Runtime        | 0.01                 |
            +---------------------------------------+
            | Runtime metric | mean                 |
            +---------------------------------------+
            | Runtimes       | [0.005, 0.015, 0.01] |
            +---------------------------------------+
            | Energy usage   | 0.001                |
            +---------------------------------------+""")

        for i, (r, e) in enumerate(
            zip(str(self.result).splitlines(), expected.splitlines())
        ):
            if r != e:
                print(f"Issue on line {i}:\n>{r}\n<{e}")
        self.assertEqual(str(self.result), expected)

    def test_init_with_dataset_id(self):
        """
        Tests to check that the multifit id is setup correctly
        """
        controller = self.controller
        problem = self.controller.problem

        chi_sq = [10, 5, 1]
        runtimes = [0.005, 0.015, 0.01]
        controller.final_params = [
            np.array([1, 3, 4, 4]),
            np.array([2, 3, 57, 8]),
            np.array([4, 2, 5, 1]),
        ]

        problem.data_x = [
            np.array([3, 2, 1, 4]),
            np.array([5, 1, 2, 3]),
            np.array([6, 7, 8, 1]),
        ]
        problem.data_y = [
            np.array([2, 1, 7, 40]),
            np.array([8, 9, 4, 2]),
            np.array([7, 4, 4, 2]),
        ]
        problem.data_e = [
            np.array([1, 1, 1, 1]),
            np.array([2, 2, 2, 1]),
            np.array([2, 3, 4, 4]),
        ]
        problem.sorted_index = [
            np.array([2, 1, 0, 3]),
            np.array([1, 2, 3, 0]),
            np.array([3, 0, 1, 2]),
        ]

        result = FittingResult(
            controller=controller,
            accuracy=chi_sq,
            runtimes=runtimes,
            dataset=1,
        )

        self.assertTrue(np.isclose(result.data_x, problem.data_x[1]).all())
        self.assertTrue(np.isclose(result.data_y, problem.data_y[1]).all())
        self.assertTrue(np.isclose(result.data_e, problem.data_e[1]).all())
        self.assertTrue(
            np.isclose(result.sorted_index, problem.sorted_index[1]).all()
        )

        self.assertTrue(
            np.isclose(controller.final_params[1], result.params).all()
        )
        self.assertEqual(chi_sq[1], result.accuracy)

    @parameterized.expand(
        [
            ("mean", [0.005, 0.015, 0.01], 0.01),
            ("mean", [1.00, 2.00, 3.00], 2.0),
            ("mean", [3.00], 3.0),
            ("mean", [np.inf, 2.00, 3.00], np.inf),
            ("mean", [np.inf, np.inf, np.inf], np.inf),
            ("minimum", [1.00, 2.00, 3.00, 4.00, 6.00], 1.00),
            ("minimum", [0, 2.00, 3.00, 4.00, 6.00], 0),
            ("maximum", [0, 2.00, 3.00, 4.00, 6.00], 6.00),
            ("maximum", [0], 0),
            ("first", [40, 100, 10], 40),
            ("median", [0, 3.00, 2.00, 4.00, 6.00], 3.0),
            ("median", [0, 2.00, 3.00, 4.00, 6.00, 10.0], 3.5),
            ("harmonic", [2.00, 5.00, 4.00, 6.00], 3.58209),
            ("harmonic", [2.00, 5.00, 4.00, 6.00, 10.0, 20.0], 4.73684),
            ("harmonic", [0, 5.00, 4.00, 6.00, 10.0, 20.0], 0),
            ("trim", [0, 5.00, 4.00, 6.00, 10.0, 20.0], 6.25),
            ("trim", [1.0, 4.00, 6.00, 10.0, 20.0, 40], 10),
        ]
    )
    def test_runtime_metrics(self, metric, runtimes, expected):
        """
        Tests the runtime metrics calculations within FittingResults
        """
        result = FittingResult(
            controller=self.controller,
            runtimes=runtimes,
            runtime_metric=metric,
        )
        self.assertAlmostEqual(expected, result.runtime, places=5)

    @patch(
        "fitbenchmarking.utils.fitbm_result.harmonic_mean",
        side_effect=StatisticsError,
    )
    def test_harmonic_runtime_is_inf_when_error(self, mock):
        """
        Tests the harmonic runtime is set to np.inf in case of invalid values.
        """
        result = FittingResult(
            controller=self.controller,
            runtimes=[0, -5, -10],
            runtime_metric="harmonic",
        )
        self.assertEqual(np.inf, result.runtime)

    @parameterized.expand(
        [
            (np.inf, np.inf, np.inf, False),
            (np.nan, np.nan, np.inf, False),
            (1, 0.01, 100, False),
            (1e-10, 0, 1, True),
            (2e-10, 0, 2, True),
            (1e-5, 0, 1e5, True),
        ]
    )
    def test_norm_acc(self, acc, min_acc, expected, warn):
        """
        Test norm_acc returns the expected results and raises the warning.
        """
        self.result.accuracy = acc
        self.result.min_accuracy = min_acc
        if warn:
            with self.assertLogs(LOGGER, level="WARNING") as log:
                self.assertEqual(self.result.norm_acc, expected)
                self.assertIn(
                    "The min accuracy of the dataset is 0. The "
                    "relative performance will be approximated "
                    "using a min of 1e-10.",
                    log.output[0],
                )
        else:
            self.assertEqual(self.result.norm_acc, expected)

    @parameterized.expand(
        [
            (0.004, 0.002, 2.0),
            (0.001, np.inf, np.inf),
            (0.001, np.nan, np.inf),
        ]
    )
    def test_norm_energy(self, energy, min_energy, expected):
        """
        Test norm_energy returns the expected result.
        """
        self.result.energy = energy
        self.result.min_energy = min_energy
        self.assertEqual(self.result.norm_energy, expected)

    def test_norm_energy_is_cached(self):
        """
        Test that norm_energy caches its calculated value.
        """
        self.result.energy = 0.004
        self.result.min_energy = 0.002
        self.assertEqual(self.result.norm_energy, 2.0)

        self.result.energy = 0.100
        self.result.min_energy = 0.001
        self.assertEqual(self.result.norm_energy, 2.0)

    def test_norm_energy_setter(self):
        """
        Test that norm_energy can be set explicitly.
        """
        self.result.norm_energy = 3.5
        self.assertEqual(self.result.norm_energy, 3.5)

    @parameterized.expand(
        [
            ("mean", [0.005, 0.015, 0.01], 0.001, 10),
            ("minimum", [1.00, 2.00, 3.00, 4.00, 6.00], 0.05, 20),
            ("maximum", [0, 2.00, 3.00, 4.00, 6.00], 3.00, 2),
            ("first", [40, 100, 10], 10, 4),
            ("median", [0, 2.00, 3.00, 4.00, 6.00, 10.0], 0.5, 7),
            ("harmonic", [2.00, 5.00, 4.00, 6.00, 10.0, 20.0], 4.73684, 1),
            ("trim", [0, 5.00, 4.00, 6.00, 10.0, 20.0], 0.25, 25),
        ]
    )
    def test_norm_runtime_finite_min(
        self, metric, runtimes, min_runtime, expected
    ):
        """
        Test that norm_runtime is correct when min_runtime is finite.
        """
        result = FittingResult(
            controller=self.controller,
            runtimes=runtimes,
            runtime_metric=metric,
        )
        setattr(result, "min_" + metric + "_runtime", min_runtime)
        self.assertAlmostEqual(expected, result.norm_runtime(metric), places=5)

    def test_norm_runtime_infinite_min(self):
        """
        Test that norm_runtime is correct when min_runtime is infinite.
        """
        self.result.runtime = np.inf
        self.result.min_runtime = np.inf
        self.assertEqual(self.result.norm_runtime(), np.inf)

    def test_sanitised_name(self):
        """
        Test that sanitised names are correct.
        """
        self.result.name = "test, name with commas"
        self.assertEqual(self.result.sanitised_name, "test_name_with_commas")

    def test_modified_minimizer_name_no_software(self):
        """
        Test modified minimizer name is correct when not including software.
        """
        self.result.software_tag = "s1"
        self.result.minimizer_tag = "m1"
        self.result.jacobian_tag = "j1"
        self.result.hessian_tag = "h1"
        self.assertEqual(
            self.result.modified_minimizer_name(False), "m1: j:j1 h:h1"
        )

    def test_modified_minimizer_name_with_software(self):
        """
        Test modified minimizer name is correct when including software.
        """
        self.result.software_tag = "s1"
        self.result.minimizer_tag = "m1"
        self.result.jacobian_tag = "j1"
        self.result.hessian_tag = "h1"
        self.assertEqual(
            self.result.modified_minimizer_name(True), "m1 [s1]: j:j1 h:h1"
        )

    def test_sanitised_min_name_no_software(self):
        """
        Test that sanitised minimizer names are correct without software.
        """
        self.result.software_tag = "s1"
        self.result.minimizer_tag = "m1"
        self.result.jacobian_tag = "j1"
        self.result.hessian_tag = "h1"
        self.assertEqual(self.result.sanitised_min_name(False), "m1_jj1_hh1")

    def test_sanitised_min_name_with_software(self):
        """
        Test that sanitised minimizer names are correct with software.
        """
        self.result.software_tag = "s1"
        self.result.minimizer_tag = "m1"
        self.result.jacobian_tag = "j1"
        self.result.hessian_tag = "h1"
        self.assertEqual(
            self.result.sanitised_min_name(True), "m1_[s1]_jj1_hh1"
        )

    def test_get_indexes_1d_cuts_spinw(self):
        """
        Test that get_indexes_1d_cuts_spinw returns expected output.
        """
        problem = self.controller.problem
        problem.additional_info["modQ_cens"] = np.array(
            [
                0.39491525,
                0.4440678,
                0.49322034,
                0.54237288,
                0.59152542,
                0.64067797,
                0.68983051,
                0.73898305,
                0.78813559,
                0.83728814,
                0.88644068,
                0.93559322,
                0.98474576,
                1.03389831,
                1.08305085,
                1.13220339,
                1.18135593,
                1.23050847,
                1.27966102,
                1.32881356,
                1.3779661,
                1.42711864,
                1.47627119,
                1.52542373,
                1.57457627,
                1.62372881,
                1.67288136,
                1.7220339,
                1.77118644,
                1.82033898,
            ]
        )

        problem.additional_info["q_cens"] = np.array(["0.8", "1.2"])
        problem.additional_info["dq"] = 0.05
        expected_ind = [
            (np.array([8, 9]),),
            (np.array([16, 17]),),
        ]
        obtained_ind = self.result.get_indexes_1d_cuts_spinw(problem)

        expected_ind_list = [tuple_i[0].tolist() for tuple_i in expected_ind]
        obtained_ind_list = [tuple_i[0].tolist() for tuple_i in obtained_ind]

        self.assertEqual(expected_ind_list, obtained_ind_list)

    def test_get_1d_cuts_spinw(self):
        """
        Test that get_1d_cuts_spinw returns expected output,
        when indexes come in tuples.
        """
        problem = self.controller.problem
        problem.additional_info["ebin_cens"] = np.array(
            [
                0.02531646,
                0.07594937,
                0.12658228,
                0.17721519,
            ]
        )
        self.result.mask = np.full((5, 4), False, dtype=bool)
        self.result.mask[0, 0] = np.nan
        array_to_cut = np.array(
            [
                0.07594937,
                0.12658228,
                0.17721519,
                0.2278481,
                0.27848101,
                0.32911392,
                0.37974684,
                0.43037975,
                0.48101266,
                0.53164557,
                0.58227848,
                0.63291139,
                0.6835443,
                0.73417722,
                0.78481013,
                0.83544304,
                0.88607595,
                0.93670886,
                0.98734177,
            ]
        )
        indexes = [(np.array([3, 4]),)]
        obtained = self.result.get_1d_cuts_spinw(indexes, array_to_cut)
        expected = (
            [
                0.20253164499999998,
                0.45569620499999997,
                0.70886076,
                0.962025315,
            ],
            np.array(
                [
                    [
                        np.nan,
                        0.27848101,
                        0.53164557,
                        0.78481013,
                    ],
                    [
                        0.07594937,
                        0.32911392,
                        0.58227848,
                        0.83544304,
                    ],
                    [
                        0.12658228,
                        0.37974684,
                        0.63291139,
                        0.88607595,
                    ],
                    [
                        0.17721519,
                        0.43037975,
                        0.6835443,
                        0.93670886,
                    ],
                    [0.2278481, 0.48101266, 0.73417722, 0.98734177],
                ]
            ),
        )
        self.assertEqual(obtained[0], expected[0])
        self.assertTrue(
            np.array_equal(obtained[1], expected[1], equal_nan="False")
        )

    def test_get_1d_cuts_spinw_when_indexes_are_not_tuples(self):
        """
        Test that get_1d_cuts_spinw returns expected output,
        when indexes are not tuples, but a single index per cut.
        """
        problem = self.controller.problem
        self.result.mask = np.full((2, 4), False, dtype=bool)
        problem.additional_info["ebin_cens"] = np.array(
            [
                0.02531646,
                0.07594937,
                0.12658228,
                0.17721519,
            ]
        )
        array_to_cut = np.array(
            [
                0.02531646,
                0.07594937,
                0.12658228,
                0.17721519,
                0.2278481,
                0.27848101,
                0.32911392,
                0.37974684,
            ]
        )
        indexes = [(np.array([1]),)]
        obtained = self.result.get_1d_cuts_spinw(indexes, array_to_cut)
        expected = (
            [[0.07594937, 0.17721519, 0.27848101, 0.37974684]],
            np.array(
                [
                    [0.02531646, 0.12658228, 0.2278481, 0.32911392],
                    [0.07594937, 0.17721519, 0.27848101, 0.37974684],
                ]
            ),
        )
        self.assertEqual(obtained[0], expected[0])
        self.assertTrue(
            np.array_equal(obtained[1], expected[1], equal_nan="False")
        )

    def test_data_x_when_plot_type_1d_cuts(self):
        """
        Test data_x is correct when plot_type is "1d_cuts".
        """
        problem = self.problem
        problem.additional_info = {
            "plot_type": "1d_cuts",
            "n_plots": 2,
            "subplot_titles": [],
            "ax_titles": [],
            "ebin_cens": np.array([0.02, 0.075, 0.126, 0.177, 0.22]),
        }

        problem.data_y = np.arange(10)
        cost_func = NLLSCostFunc(problem)
        jac = Scipy(problem=problem)
        jac.method = "2-point"
        cost_func.jacobian = jac
        hess = AnalyticHessian(problem, jac)
        cost_func.hessian = hess

        controller = ScipyController(cost_func=cost_func)
        controller.minimizer = "Newton-CG"
        controller.parameter_set = 0

        result = FittingResult(
            controller=controller,
            accuracy=self.accuracy,
            runtimes=self.runtimes,
            energy=self.energy,
        )
        obtained = result.data_x
        expected = np.array(
            [0.02, 0.075, 0.126, 0.177, 0.22, 0.02, 0.075, 0.126, 0.177, 0.22]
        )
        self.assertTrue((obtained == expected).all())

    @patch(
        "fitbenchmarking.utils.fitbm_result.FittingResult.get_indexes_1d_cuts_spinw",
        return_value=[
            (np.array([8, 9]),),
        ],
    )
    @patch(
        "fitbenchmarking.utils.fitbm_result.FittingResult.get_1d_cuts_spinw",
        return_value=(None, None),
    )
    @patch(
        "fitbenchmarking.utils.fitbm_result.BaseNLLSCostFunc.jac_res",
        return_value=np.arange(10),
    )
    @patch(
        "fitbenchmarking.utils.fitbm_result.BaseNLLSCostFunc."
        "eval_r_single_dataset",
        return_value=np.arange(10),
    )
    def test_data_x_cuts_when_plot_type_2d(
        self,
        mock_eval_r_single_dataset,
        mock_jac_res,
        mock_get_cuts,
        mock_get_indexes,
    ):
        """
        Test data_x_cuts is correct when plot_type is "2d".
        Also test that get_indexes_1d_cuts_spinw and get_1d_cuts_spinw
        get called the right amount of times.
        """
        problem = self.problem
        problem.additional_info = {
            "plot_type": "2d",
            "n_plots": 2,
            "subplot_titles": [],
            "ax_titles": [],
            "q_cens": np.array(["0.8", "1.2"]),
            "dq": 0.05,
            "ebin_cens": np.array([0.075, 0.126, 0.177]),
            "modQ_cens": np.array([0.837, 0.886, 0.935, 0.984]),
        }

        cost_func = BaseNLLSCostFunc(problem)
        jac = Scipy(problem=problem)
        jac.method = "2-point"
        cost_func.jacobian = jac
        hess = AnalyticHessian(problem, jac)
        cost_func.hessian = hess

        controller = ScipyController(cost_func=cost_func)
        controller.minimizer = "Newton-CG"
        controller.parameter_set = 0
        controller.initial_params = np.array([0, 0, 0, 0])
        controller.final_params = np.array([1, 3, 4, 4])

        result = FittingResult(
            controller=controller,
            accuracy=self.accuracy,
            runtimes=self.runtimes,
            energy=self.energy,
        )
        obtained = result.data_x_cuts
        expected = np.array([0.075, 0.126, 0.177, 0.075, 0.126, 0.177])

        self.assertTrue((obtained == expected).all())
        self.assertEqual(mock_get_indexes.call_count, 1)
        self.assertEqual(mock_get_cuts.call_count, 5)

    def test_fitting_result_gets_mask_from_problem(self):
        """
        Check that if problem has an attribute "mask", then
        the FittingResult will have that attribute too.
        """
        problem = self.problem
        problem.mask = np.array([1, 2, 3])

        result = FittingResult(
            controller=self.controller,
            accuracy=self.accuracy,
            runtimes=self.runtimes,
            energy=self.energy,
        )
        obtained = result.mask
        expected = np.array([1, 2, 3])
        self.assertTrue((obtained == expected).all())

    @parameterized.expand(
        product([True, False], ["html", "css"], [True, False])
    )
    def test_hover_text_contains_all_values(
        self, include_title, style, include_cost_func
    ):
        """
        Test that the hover text contains all the expected values.
        """
        result = copy.deepcopy(self.result)
        result.iteration_count = 50
        result.func_evals = 100

        actual = result.hover_text(
            include_title=include_title,
            style=style,
            include_cost_func=include_cost_func,
        )

        self.assertIn(f"Status: {result.status}", actual)
        self.assertIn(f"Accuracy: {result.accuracy:.4g}", actual)
        self.assertIn(
            f"{result.runtime_metric.capitalize()} runtime: "
            f"{result.runtime:.4g}",
            actual,
        )
        self.assertIn(f"Energy usage: {result.energy:.4g}", actual)
        self.assertIn(f"Iterations: {result.iteration_count}", actual)
        self.assertIn(f"Function Evaluations: {result.func_evals}", actual)

    @parameterized.expand(
        product([True, False], ["html", "css"], [True, False])
    )
    def test_hover_text_contains_title_when_requested(
        self, include_title, style, include_cost_func
    ):
        """
        Test that the hover text contains the title when requested.
        """
        result = copy.deepcopy(self.result)
        result.iteration_count = 50
        result.func_evals = 100

        actual = result.hover_text(
            include_title=include_title,
            style=style,
            include_cost_func=include_cost_func,
        )

        if include_title:
            bold_start = "<b>" if style == "html" else ""
            bold_end = "</b>" if style == "html" else ""
            title = (
                f"{bold_start}"
                f"{result.modified_minimizer_name(with_software=True)}"
                f"{bold_end} | {bold_start}{result.problem_tag}{bold_end}"
            )
            self.assertIn(title, actual)
            if include_cost_func:
                self.assertIn(
                    f"| {bold_start}{result.costfun_tag}{bold_end}", actual
                )

    @parameterized.expand(
        product([True, False], ["html", "css"], [True, False])
    )
    def test_hover_text_uses_correct_styling(
        self, include_title, style, include_cost_func
    ):
        """
        Test that the hover text uses the correct styling.
        """
        result = copy.deepcopy(self.result)
        result.iteration_count = 50
        result.func_evals = 100

        actual = result.hover_text(
            include_title=include_title,
            style=style,
            include_cost_func=include_cost_func,
        )

        if style == "html":
            self.assertIn("<br>", actual)
            self.assertNotIn(r"\a ", actual)
            if include_title:
                self.assertIn("<b>", actual)
                self.assertIn("</b>", actual)
        else:  # style == "css"
            self.assertIn(r"\a ", actual)
            self.assertNotIn("<br>", actual)
            self.assertNotIn("<b>", actual)
            self.assertNotIn("</b>", actual)

    @parameterized.expand([None, 0])
    def test_hover_text_handles_invalid_iter_count(self, iter_count):
        result = copy.deepcopy(self.result)
        result.iteration_count = iter_count
        hover_text = result.hover_text()
        self.assertIn("Iterations: not available", hover_text)

    @parameterized.expand([(np.inf, 100), (100, np.inf), (np.inf, np.inf)])
    def test_hover_text_handles_invalid_runtime_or_accuracy(
        self, runtime, accuracy
    ):
        result = copy.deepcopy(self.result)
        result.runtime = runtime
        result.min_accuracy = accuracy
        hover_text = result.hover_text()
        self.assertEqual(hover_text, f"Error: {self.result.status}")


class FitbmResultExtraPointsTests(unittest.TestCase):
    """
    Tests for problems with extra fitted points that are not data, such as
    lsqfit priors.
    """

    def setUp(self):
        """
        Create a result for an lsqfit problem with one prior and 5 data points.
        """
        problem_file = os.path.join(
            os.path.dirname(inspect.getfile(test_files)),
            "..",
            "parsing",
            "tests",
            "lsqfit",
            "with_prior_cov.txt",
        )
        self.problem = parse_problem_file(problem_file, Options())[0]
        self.problem.correct_data()

        cost_func = WhitenedNLLSCostFunc(self.problem)
        jac = Scipy(problem=self.problem)
        jac.method = "2-point"
        cost_func.jacobian = jac
        controller = ScipyController(cost_func=cost_func)
        controller.flag = 0
        controller.minimizer = "Newton-CG"
        controller.initial_params = np.array([0.0])
        controller.final_params = np.array([2.0])
        controller.parameter_set = 0
        self.result = FittingResult(
            controller=controller,
            accuracy=1.0,
            runtimes=[0.01],
            energy=0.001,
        )

    def test_plot_arrays_exclude_extra_points(self):
        """
        Test that the arrays used for plotting only have the data points.
        """
        self.assertEqual(len(self.problem.data_y), 6)
        for arr in [
            self.result.data_x,
            self.result.data_y,
            self.result.ini_y,
            self.result.fin_y,
        ]:
            self.assertEqual(len(arr), 5)
        np.testing.assert_array_equal(
            self.result.data_y, self.problem.data_y[:5]
        )
        np.testing.assert_allclose(
            self.result.fin_y, 2.0 * self.problem.data_x[:5] + 1.0
        )
        self.assertEqual(self.result.get_n_data_points(), 5)

    def test_sorted_index_only_refers_to_data_points(self):
        """
        Test that sorted_index is a permutation of the data points, i.e. the
        extra point (which sorts first as its x is 0) is dropped.
        """
        np.testing.assert_array_equal(
            np.sort(self.result.sorted_index), np.arange(5)
        )

    def test_residuals_and_jacobian_keep_extra_points(self):
        """
        Test that r_x and jac_x still include the extra points, which are
        needed to check whether the fit is at a local minimum.
        """
        self.assertEqual(len(self.result.r_x), 6)
        self.assertEqual(self.result.jac_x.shape, (6, 1))


if __name__ == "__main__":
    unittest.main()
