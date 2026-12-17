"""
This file implements a parser for lsqfit-specific problem definitions.
"""

import importlib
import re
import sys
import typing
from pathlib import Path

import numpy as np
from scipy.linalg import block_diag

from fitbenchmarking.parsing.fitbenchmark_parser import FitbenchmarkParser
from fitbenchmarking.utils.exceptions import ParsingError
from fitbenchmarking.utils.log import get_logger

LOGGER = get_logger()

# Cost functions that use the data uncertainties, and so weight the priors
_PRIOR_COST_FUNCS = ("whitened_nlls", "weighted_nlls")


class LsqfitParser(FitbenchmarkParser):
    """
    Parser for FitBenchmark problems with lsqfit-specific metadata.

    Extends FitbenchmarkParser to read covariance matrices from *_cov.txt
    files, storing them in problem.additional_info, and to support Gaussian
    priors on the fit parameters.
    """

    def __init__(self, filename, options):
        super().__init__(filename, options)
        self._prior = None

    def _create_function(self) -> typing.Callable:
        """
        Create a callable function from the lsqfit model specification.

        Expected function format:
        function='module=functions/functions,func=periodic_cosh,a=0.1,E=0.7,Nt=48'
        or
        function='module=functions,func=periodic_cosh,a=0.1,E=0.7,Nt=48'

        Parameters listed in the optional ``fixed_params`` problem file entry
        are held constant during fitting; all remaining parameters are free.

        If the optional ``prior`` entry is given, the returned function
        evaluates the model at ``x`` without its trailing prior placeholders
        and appends the prior parameters themselves, matching the data
        augmentation done in :meth:`_set_data_points`.

        :return: A callable function
        :rtype: callable
        """
        pf = self._parsed_func[0]
        module_path_str = pf["module"]
        func_name = pf["func"]

        base_path = Path(self._filename).parent
        module_file_path = base_path / f"{module_path_str}.py"
        module_dir = module_file_path.parent
        module_name = module_file_path.stem

        sys.path.append(str(module_dir))
        module = importlib.import_module(module_name)
        model_func = getattr(module, func_name)

        fixed_names = {
            name.strip()
            for name in self._entries.get("fixed_params", "").split(",")
            if name.strip()
        }

        excluded = {"module", "func"} | fixed_names
        param_names = [k for k in pf if k not in excluded]
        fixed_params = {k: pf[k] for k in fixed_names if k in pf}

        self._equation = func_name
        self._starting_values = [{n: pf[n] for n in param_names}]

        def model(x, params):
            return model_func(
                x, **dict(zip(param_names, params)), **fixed_params
            )

        self._prior = self._parse_prior(param_names)
        if self._prior is None:

            def fit_function(x, *params):
                return model(x, params)

            return fit_function

        prior_idx = [param_names.index(n) for n in self._prior["names"]]

        def fit_function_with_prior(x, *params):
            return np.concatenate(
                [
                    np.ravel(model(np.asarray(x)[: -len(prior_idx)], params)),
                    [params[i] for i in prior_idx],
                ]
            )

        return fit_function_with_prior

    def _parse_prior(self, param_names: list) -> dict | None:
        """
        Parse the optional ``prior`` problem definition entry.

        The entry is a comma-separated list of ``name=mean+-sdev`` items, e.g.
        ``prior = 'a=0.02+-0.05,E=0.4+-0.2'``. Each name must be a free
        parameter (i.e. in the ``function`` entry and not in
        ``fixed_params``) and each standard deviation must be positive.
        Parameters without a prior are unconstrained.

        :param param_names: Names of the free parameters
        :type param_names: list
        :return: ``{"names": [...], "mean": array, "sdev": array}``, or None
                 when ``prior`` is not specified
        :rtype: dict or None
        :raises ParsingError: If the entry is malformed or inconsistent with
            the rest of the problem definition.
        """
        if "prior" not in self._entries:
            return None

        if (
            "jac" in self._entries
            or str(self._entries.get("fit_ranges", "")).strip()
        ):
            raise ParsingError(
                "'prior' cannot be combined with 'jac' or 'fit_ranges' in an "
                "lsqfit problem definition."
            )

        unsupported = [
            c
            for c in self.options.cost_func_type
            if c not in _PRIOR_COST_FUNCS
        ]
        if unsupported:
            LOGGER.warning(
                "The prior is only weighted by its standard deviation for "
                "%s; it will be treated as ordinary data for %s.",
                list(_PRIOR_COST_FUNCS),
                unsupported,
            )

        names, means, sdevs = [], [], []
        for item in filter(str.strip, self._entries["prior"].split(",")):
            # name = mean +- sdev, where the mean is a decimal number with an
            # optional sign and exponent, and the sdev is the same but unsigned
            match = re.fullmatch(
                r"\s*(\w+)\s*=\s*"
                r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*\+-\s*"
                r"((?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*",
                item,
            )
            if match is None:
                raise ParsingError(
                    f"Could not parse prior '{item.strip()}'; expected the "
                    "format 'name=mean+-sdev' with numerical values."
                )
            name, mean, sdev = match[1], float(match[2]), float(match[3])
            if name not in param_names or name in names:
                raise ParsingError(
                    f"Prior for '{name}' must be given once, for one of the "
                    f"free parameters {param_names}."
                )
            if sdev <= 0:
                raise ParsingError(
                    f"Prior for '{name}' needs a positive standard deviation."
                )
            names.append(name)
            means.append(mean)
            sdevs.append(sdev)

        if not names:
            raise ParsingError("The 'prior' entry has no priors in it.")

        return {
            "names": names,
            "mean": np.array(means),
            "sdev": np.array(sdevs),
        }

    def _set_data_points(self, data_points: list, fit_ranges: list) -> None:
        """
        Set the data points, appending the priors (if any) as extra data.

        Each prior adds one data point with ``x=0`` (a placeholder, ignored by
        the model function), ``y`` equal to the prior mean and ``e`` equal to
        the prior standard deviation. If the data has no errors, they are set
        to ``sqrt(abs(y))``, the value used for data without errors
        elsewhere, so that the prior standard deviations are not overwritten.

        :param data_points: A list of data points.
        :type data_points: list
        :param fit_ranges: A list of fit ranges.
        :type fit_ranges: list
        """
        super()._set_data_points(data_points, fit_ranges)
        if self._prior is None:
            return

        fp = self.fitting_problem
        n_prior = len(self._prior["names"])
        data_e = np.sqrt(np.abs(fp.data_y)) if fp.data_e is None else fp.data_e
        fp.data_x = np.concatenate([fp.data_x, np.zeros(n_prior)])
        fp.data_y = np.concatenate([fp.data_y, self._prior["mean"]])
        fp.data_e = np.concatenate([data_e, self._prior["sdev"]])

    def _get_equation(self) -> str:
        """
        Returns the function name as the equation.

        :return: The function name
        :rtype: str
        """
        return self._equation

    def _get_starting_values(self) -> list:
        """
        Returns the starting values for the problem.

        :return: The starting values from the function definition
        :rtype: list
        """
        return self._starting_values

    def _set_additional_info(self):
        """
        Parse and store the lsqfit covariance matrix.

        Calls the parent implementation then, if ``covariance_file`` is given
        in the problem definition, loads that file and stores it in
        ``problem.additional_info['covariance']``. If priors are present the
        matrix is extended with a diagonal block of the prior variances.
        """
        super()._set_additional_info()

        if self._prior is not None:
            # Fitted, but not plotted or counted as data (see FittingResult)
            self.fitting_problem.additional_info["n_extra_points"] = len(
                self._prior["names"]
            )

        cov = self._parse_covariance()
        if cov is not None:
            if self._prior is not None:
                # Priors are independent of the data and of each other
                cov = block_diag(cov, np.diag(self._prior["sdev"] ** 2))
            self.fitting_problem.additional_info["covariance"] = cov

    def _parse_covariance(self) -> np.ndarray | None:
        """
        Load the covariance matrix from the path given by ``covariance_file``
        in the problem definition file.

        The path is resolved relative to the problem definition file's
        directory. Returns ``None`` when ``covariance_file`` is not specified.

        :return: Covariance matrix, or None
        :rtype: np.ndarray or None
        """
        if "covariance_file" not in self._entries:
            return None

        cov_path = (
            Path(self._filename).parent / self._entries["covariance_file"]
        )
        return np.loadtxt(cov_path)
