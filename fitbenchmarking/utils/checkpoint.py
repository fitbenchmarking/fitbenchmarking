"""
This file implements a checkpointclass to save results as they are
generated.
This is also used to read in checkpointed data.
"""

import json
import os
import pickle
import sys
from base64 import a85decode, a85encode
from tempfile import TemporaryDirectory

import numpy as np

from fitbenchmarking.utils.exceptions import CheckpointError
from fitbenchmarking.utils.fitbm_result import FittingResult
from fitbenchmarking.utils.log import get_logger
from fitbenchmarking.utils.options import Options

LOGGER = get_logger()


class Checkpoint:
    """
    A class to build a checkpoint file.
    Each run can be added to the file as they finish.
    This class must be finalised to create the checkpoint.
    """

    def __init__(self, options: Options):
        """
        Set up a new Checkpoint class
        """
        # Labels for all finalised groups
        self.finalised_labels: list[str] = []
        # Flag for if the file has been locked post writing
        self.finalised: bool = False

        # True if next result is the first in a group
        self.first_result = True
        # Problems that have been written already in the current group
        self.problem_names: list[str] = []
        # Input filenames skipped during parsing per group (populated on load)
        self.skipped_problems: dict[str, list[str]] = {}

        # Options to define behavior
        self.options = options

        # File paths for temp files
        self.dir: TemporaryDirectory | None = None
        self.problems_file: str | None = None
        self.results_file: str | None = None

        # The persistent checkpoint file
        self.cp_file: str = os.path.join(
            self.options.results_dir, self.options.checkpoint_filename
        )

        # Saves the config
        self.config = {
            "python_version": (
                f"{sys.version_info.major}."
                f"{sys.version_info.minor}."
                f"{sys.version_info.micro}"
            ),
            "numpy_version": np.__version__,
        }

    def add_result(self, result: FittingResult):
        """
        Add the result to the checkpoint file.

        :param result: The result to add.
        :type result: FittingResult
        """
        if self.finalised:
            raise RuntimeError(
                "Cannot add to checkpoint - checkpoint has been finalised."
            )

        if self.first_result:
            if not self.finalised_labels:
                if not os.path.exists(self.options.results_dir):
                    os.makedirs(self.options.results_dir)
                with open(self.cp_file, "w", encoding="utf-8") as f:
                    f.write("{\n")

            self.dir = TemporaryDirectory()
            self.problems_file = os.path.join(
                self.dir.name, "problems_tmp.txt"
            )
            self.results_file = os.path.join(self.dir.name, "results_tmp.txt")
            with open(self.results_file, "w", encoding="utf-8") as f:
                f.write("[\n")
            with open(self.problems_file, "w", encoding="utf-8") as f:
                f.write("{\n")

        self._add_problem(result)

        as_dict = {
            "name": result.name,
            "fin_params": _compress(result.params),
            "fin_params_str": result.fin_function_params,
            "accuracy": result.accuracy,
            "runtime": result.runtime,
            "runtimes": result.runtimes,
            "runtime_metric": result.runtime_metric,
            "energy": result.energy,
            "iteration_count": result.iteration_count,
            "func_evals": result.func_evals,
            "flag": result.error_flag,
            "multistart": result.multistart,
            "params_pdfs": result.params_pdfs,
            "plot_info": result.plot_info,
            "software": result.software,
            "minimizer": result.minimizer,
            "jacobian": result.jac,
            "hessian": result.hess,
            "software_tag": result.software_tag,
            "minimizer_tag": result.minimizer_tag,
            "jacobian_tag": result.jacobian_tag,
            "hessian_tag": result.hessian_tag,
            "costfun_tag": result.costfun_tag,
            "r": _compress(result.r_x),
            "J": _compress(result.jac_x),
            "fin_y": _compress(result.fin_y),
            "tags": result.algorithm_type,
            "status": result.status,
        }

        with open(self.results_file, "a", encoding="utf-8") as f:
            if not self.first_result:
                f.write(",\n")
            f.write("      {\n")
            f.write(json.dumps(as_dict, indent=8)[2:-2])
            f.write("\n      }")

        self.first_result = False

    def _add_problem(self, result: FittingResult):
        """
        Add a problem to the problem file if it hasn't already been added.
        (assumes problems have unique names)

        :param result: The result data to take the problem from
        :type result: FittingResult
        """
        if self.finalised:
            raise RuntimeError(
                "Cannot add to checkpoint - checkpoint has been finalised."
            )

        if result.name in self.problem_names:
            return

        as_dict = {
            "name": result.name,
            "multivar": result.multivariate,
            "format": result.problem_format,
            "ini_params": _compress(result.initial_params),
            "ini_params_str": result.ini_function_params,
            "ini_y": _compress(result.ini_y),
            "x": _compress(result.data_x),
            "y": _compress(result.data_y),
            "e": _compress(result.data_e),
            "sorted_idx": _compress(result.sorted_index),
            "problem_tag": result.problem_tag,
            "problem_desc": result.problem_desc,
            "equation": result.equation,
            "plot_scale": result.plot_scale,
        }

        with open(self.problems_file, "a", encoding="utf-8") as f:
            if self.problem_names:
                f.write(",\n")
            f.write(
                f'      "{result.name}": {{\n'
                f"{json.dumps(as_dict, indent=8)[2:-2]}\n      }}"
            )

        self.problem_names.append(result.name)

    def finalise_group(
        self,
        label="benchmark",
        failed_problems=None,
        unselected_minimizers=None,
        skipped_problems=None,
    ):
        """
        Combine the problem and results file into the main checkpoint file.

        :param label: Label for the problem group
        :type label: str
        :param failed_problems: Problems where all minimizers failed
        :type failed_problems: list[str] | None
        :param unselected_minimizers: Unselected minimizers by software
        :type unselected_minimizers: dict[str, list[str]] | None
        :param skipped_problems: Input filenames skipped during parsing
        :type skipped_problems: list[str] | None
        """
        if label in self.finalised_labels or self.first_result:
            return

        if failed_problems is None:
            failed_problems = []
        if unselected_minimizers is None:
            unselected_minimizers = {}

        group_meta = {
            "failed_problems": failed_problems,
            "unselected_minimizers": unselected_minimizers,
            "config": self.config,
        }
        if skipped_problems:
            unique_skipped = list(
                dict.fromkeys(
                    str(p)
                    for p in skipped_problems
                    if p is not None and str(p).strip()
                )
            )
            if unique_skipped:
                group_meta["skipped_problems"] = unique_skipped

        with open(self.cp_file, "a", encoding="utf-8") as f:
            if self.finalised_labels:
                f.write(",\n")
            f.write(f'  "{label}": {{\n    "problems": ')
            if self.problems_file is not None:
                with open(self.problems_file, encoding="utf-8") as tmp:
                    f.write(tmp.read())
            else:
                f.write("    {")
            f.write('\n    },\n    "results": ')
            if self.results_file is not None:
                with open(self.results_file, encoding="utf-8") as tmp:
                    f.write(tmp.read())
            else:
                f.write("    [")
            f.write("\n    ],\n    ")
            f.write(json.dumps(group_meta, indent=4)[6:-1])
            f.write("  }")

        self.finalised_labels.append(label)
        self.first_result = True
        self.problem_names = []

    def finalise(self):
        """
        Add the trailing bracket to validate the json.
        """
        # Has the file already been finalised?
        if self.finalised:
            return

        # Has the file been started?
        if not self.finalised_labels and self.first_result:
            return

        # Has the last group been finalised?
        if not self.first_result:
            self.finalise_group(label="incomplete_group")

        with open(self.cp_file, "a", encoding="utf-8") as f:
            f.write("\n}")
        self.finalised = True

    def load(
        self,
    ) -> tuple[
        dict[str, list[FittingResult]], dict, dict[str, list[str]], dict
    ]:
        """
        Load fitting results from a checkpoint file along with
        failed problems and unselected minimizers.

        :return: Instantiated fitting results,
                 unselected minimizers, failed problems
                 config
        :rtype: Tuple[dict[str, list[FittingResult]],
                      dict, dict[str, list[str]], dict]
        """
        output: dict[str, list[FittingResult]] = {}
        unselected_minimizers: dict[str, list[str]] = {}
        failed_problems: dict[str, list[str]] = {}
        self.skipped_problems = {}

        for f in [
            self.options.checkpoint_filename,
            os.path.join(
                self.options.results_dir, self.options.checkpoint_filename
            ),
        ]:
            if os.path.isfile(f):
                filename: str = f
                break
        else:
            raise CheckpointError("Could not find checkpoint file.")

        with open(filename, encoding="utf-8") as f:
            tmp = json.load(f)

        for label, group in tmp.items():
            output[label] = []

            problems = group["problems"]
            results = group["results"]
            unselected_minimizers[label] = group["unselected_minimizers"]
            failed_problems[label] = group["failed_problems"]
            self.skipped_problems[label] = group.get("skipped_problems", [])
            config = group.get(
                "config",
                {
                    "python_version": "info_unavaliable",
                    "numpy_version": "info_unavaliable",
                },
            )

            if (
                config["numpy_version"] != self.config["numpy_version"]
                and config["numpy_version"] != "info_unavaliable"
            ):
                LOGGER.warning(
                    "The numpy version used when generating this checkpoint "
                    "file was %s. However, the numpy"
                    " version of the current environment is "
                    "%s. This might lead "
                    "to issues while producing results. Try installing"
                    " %s to view these results.",
                    config["numpy_version"],
                    self.config["numpy_version"],
                    config["numpy_version"],
                )

            # Unpickle problems so that we use 1 shared object for all results
            # per array
            for p in problems.values():
                p["ini_y"] = _decompress(p["ini_y"])
                p["x"] = _decompress(p["x"])
                p["y"] = _decompress(p["y"])
                p["e"] = _decompress(p["e"])
                p["sorted_idx"] = _decompress(p["sorted_idx"])
                p["ini_params"] = _decompress(p["ini_params"])

            for r in results:
                new_result = FittingResult.__new__(FittingResult)
                new_result.init_blank()

                new_result.params = _decompress(r["fin_params"])
                new_result.fin_function_params = r["fin_params_str"]
                new_result.accuracy = r["accuracy"]
                new_result.runtime = r["runtime"]
                new_result.runtimes = r["runtimes"]
                new_result.runtime_metric = r["runtime_metric"]
                new_result.energy = r["energy"]
                new_result.iteration_count = r["iteration_count"]
                new_result.func_evals = r["func_evals"]
                new_result.error_flag = r["flag"]
                new_result.multistart = r["multistart"]
                new_result.params_pdfs = r["params_pdfs"]
                new_result.plot_info = r["plot_info"]
                new_result.software = r["software"]
                new_result.minimizer = r["minimizer"]
                new_result.jac = r["jacobian"]
                new_result.hess = r["hessian"]
                new_result.software_tag = r["software_tag"]
                new_result.minimizer_tag = r["minimizer_tag"]
                new_result.jacobian_tag = r["jacobian_tag"]
                new_result.hessian_tag = r["hessian_tag"]
                new_result.costfun_tag = r["costfun_tag"]
                new_result.fin_y = _decompress(r["fin_y"])
                new_result.r_x = _decompress(r["r"])
                new_result.jac_x = _decompress(r["J"])
                new_result.algorithm_type = r["tags"]
                new_result.status = r.get("status", "unknown")

                new_result.name = r["name"]
                p = problems[new_result.name]
                new_result.multivariate = p["multivar"]
                new_result.problem_format = p["format"]
                new_result.initial_params = p["ini_params"]
                new_result.ini_function_params = p["ini_params_str"]
                new_result.data_x = p["x"]
                new_result.data_y = p["y"]
                new_result.data_e = p["e"]
                new_result.sorted_index = p["sorted_idx"]
                new_result.ini_y = p["ini_y"]
                new_result.problem_tag = p["problem_tag"]
                new_result.problem_desc = p["problem_desc"]
                new_result.equation = p["equation"]
                new_result.plot_scale = p["plot_scale"]

                output[label].append(new_result)

        return output, unselected_minimizers, failed_problems, config


def _compress(value):
    """
    Compress a python object into an ascii string

    :param value: The value to compress
    :type value: list
    :return: The compressed string ready for writing to json file
    :rtype: str
    """
    # set protocol to 4 as default switched to 5 in python 3.14
    return a85encode(pickle.dumps(value, protocol=4)).decode("ascii")


def _decompress(value: str):
    """
    Decompress a compressed string value

    :param value: The string to decompress
    :type value: str
    :return: The decompressed value
    :rtype: list
    """
    return pickle.loads(a85decode(value.encode("ascii")))
