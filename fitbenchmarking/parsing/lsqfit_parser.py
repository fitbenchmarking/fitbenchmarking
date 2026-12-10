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


class LsqfitParser(FitbenchmarkParser):
    """
    Parser for FitBenchmark problems with lsqfit-specific metadata.

    Extends FitbenchmarkParser to read covariance matrices from *_cov.txt
    files, storing them in problem.additional_info, and to support Gaussian
    priors on the fit parameters.

    A prior is handled as lsqfit does: each prior is an extra data point
    whose value is the prior mean, whose uncertainty is the prior standard
    deviation, and whose model value is the parameter itself. The problem's
    data, model and (if present) covariance matrix are augmented accordingly,
    so that the ``whitened_nlls`` cost function (or ``weighted_nlls`` when the
    data errors are independent) minimises the lsqfit objective

    .. math:: (y - f(x, p))^T C^{-1} (y - f(x, p))
              + \\sum_i (p_i - \\mu_i)^2 / \\sigma_i^2
    """

    # Parsed priors (see _parse_prior), or None when no prior is given
    _prior = None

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
        evaluates the model at the first ``n_data`` entries of ``x`` and
        appends the prior parameters themselves, matching the data
        augmentation done in :meth:`_set_data_points`. This is used when ``x``
        has ``n_data`` entries followed by the zero placeholders for the
        priors; for any other ``x`` it returns the plain model values.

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

        # Parameters listed in fixed_params are baked into the closure
        fixed_names = set()
        if "fixed_params" in self._entries:
            fixed_names = {
                name.strip()
                for name in self._entries["fixed_params"].split(",")
                if name.strip()
            }

        excluded = {"module", "func"} | fixed_names
        param_names = [k for k in pf if k not in excluded]
        fixed_params = {k: pf[k] for k in fixed_names if k in pf}

        self._equation = func_name
        self._starting_values = [{n: pf[n] for n in param_names}]

        def model(x, params):
            param_dict = dict(zip(param_names, params))
            param_dict.update(fixed_params)
            return model_func(x, **param_dict)

        self._prior = self._parse_prior(param_names)
        if self._prior is None:

            def fit_function(x, *params):
                return model(x, params)

            return fit_function

        prior_idx = [param_names.index(n) for n in self._prior["names"]]
        # n_data is filled in by _set_data_points
        self._prior["n_data"] = None
        prior = self._prior

        def fit_function_with_prior(x, *params):
            x = np.asarray(x)
            n_data = prior["n_data"]
            if (
                n_data is None
                or len(x) != n_data + len(prior_idx)
                or np.any(x[n_data:] != 0)
            ):
                return model(x, params)
            return np.concatenate(
                [
                    np.ravel(model(x[:n_data], params)),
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

        if "jac" in self._entries:
            raise ParsingError(
                "An analytic Jacobian ('jac') cannot be combined with "
                "'prior' in an lsqfit problem definition."
            )
        if self._entries.get("fit_ranges", "").strip():
            raise ParsingError(
                "'fit_ranges' cannot be combined with 'prior' in an lsqfit "
                "problem definition."
            )

        names, means, sdevs = [], [], []
        for item in self._entries["prior"].split(","):
            if not item.strip():
                continue
            match = re.fullmatch(
                r"\s*(\w+)\s*=\s*(\S+?)\s*\+-\s*(\S+)\s*", item
            )
            if match is None:
                raise ParsingError(
                    f"Could not parse prior '{item.strip()}'; "
                    "expected the format 'name=mean+-sdev'."
                )
            name, mean, sdev = match.groups()
            if name not in param_names:
                raise ParsingError(
                    f"Prior given for '{name}', which is not a free "
                    f"parameter. Free parameters are: {param_names}."
                )
            if name in names:
                raise ParsingError(f"Prior given twice for '{name}'.")
            try:
                mean, sdev = float(mean), float(sdev)
            except ValueError as err:
                raise ParsingError(
                    f"Prior for '{name}' must have numerical values."
                ) from err
            if not np.isfinite(mean) or not np.isfinite(sdev) or sdev <= 0:
                raise ParsingError(
                    f"Prior for '{name}' needs a finite mean and a finite, "
                    "positive standard deviation."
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
        the model function), ``y`` equal to the prior mean and, if errors are
        present, ``e`` equal to the prior standard deviation.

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
        self._prior["n_data"] = len(fp.data_y)
        fp.data_x = np.concatenate([fp.data_x, np.zeros(n_prior)])
        fp.data_y = np.concatenate([fp.data_y, self._prior["mean"]])
        if fp.data_e is not None:
            fp.data_e = np.concatenate([fp.data_e, self._prior["sdev"]])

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
