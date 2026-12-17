.. _lsqfit_format:

******************
lsqfit File Format
******************

The lsqfit file format is based on :ref:`native`, extended to support
problems that use external Python functions and include covariance matrices.

An example of an lsqfit problem is:

.. literalinclude:: ../../../../examples/benchmark_problems/CCPTEP_lsqfit_samples/ASB1M4_av.txt

As in the native format, an input file must start with a comment indicating
that it is a FitBenchmarking problem followed by a number of key value pairs.
Available keys can be seen in :ref:`native` and below:

software
  Must be ``'lsqfit'`` to trigger the lsqfit parser.

name, description
  As described in the native format.

input_file
  The name of a file containing the data to fit, as described in the native
  format. The file must be in a subdirectory named ``data_files`` and follow
  the standard ``# x y e`` column convention.

covariance_file
  An optional path to a file containing the covariance matrix for the
  problem, relative to the problem file directory. For example:

  .. code-block:: text

     covariance_file = 'data_files/ASB2M2_v_cov.txt'

  When specified, the matrix is loaded and stored internally. To use it in
  the objective function you must select the ``whitened_nlls`` cost function
  (see :ref:`fitting_option`). Using any other cost function when a
  covariance matrix is present will produce a warning.

function
  Specifies the model function with the format:
  ``module=<path>,func=<name>,param1=val1,param2=val2,...``

  - *module*: Path to Python module containing the function (relative to the
    problem file directory). Supports nested paths such as
    ``functions/periodic_cosh_function``.
  - *func*: Name of the function to call in the module.
  - Additional parameters: Starting values for each parameter (parsed as
    floats if possible).

  The function specified must accept ``x`` as the first argument (the
  independent variable) and accept parameters as keyword arguments matching
  the names specified in the ``function`` field. For example:

  .. code-block:: python

      import numpy as np

      def periodic_cosh(x, a, E, Nt):
          return a**2 * (np.exp(-E * x) + np.exp(-E * (Nt - x)))

fixed_params
  An optional comma-separated list of parameter names to hold fixed during
  fitting. Each name must appear in the ``function`` field; its value is
  taken from the starting value given there.

  For example, with ``function = '...,Nt=48'``, setting
  ``fixed_params = 'Nt'`` keeps ``Nt`` fixed at ``48`` throughout the fit.

prior
  An optional comma-separated list of Gaussian priors on free parameters, in
  the format ``name=mean+-sdev``. For example:

  .. code-block:: text

     prior = 'a=0.03+-0.05,E=0.5+-0.3'

  Priors are treated as in lsqfit: each prior is an extra data point whose
  value is the prior mean, whose uncertainty is the prior standard deviation
  and whose model value is the parameter itself. FitBenchmarking appends
  these points to the data (with ``x = 0`` as a placeholder), extends the model
  function to return the parameters after the model values and, if a
  ``covariance_file`` is given, extends the covariance matrix with a diagonal
  block of the prior variances. The fit therefore minimises

  .. math::

     (y - f(x, p))^T C^{-1} (y - f(x, p)) + \sum_i \frac{(p_i - \mu_i)^2}{\sigma_i^2},

  which is the ``chi2`` of ``lsqfit.nonlinear_fit``, where :math:`\mu_i` and
  :math:`\sigma_i` are the mean and standard deviation of the prior for
  parameter :math:`i`. Parameters without a prior are unconstrained.

  To include the priors in the objective you must select a cost function that
  uses the data uncertainties: ``whitened_nlls`` (with a ``covariance_file``)
  or, if the data errors are independent, ``weighted_nlls``. Other cost
  functions treat the prior points as ordinary, equally weighted data.

  Each name must be a free parameter, so it cannot be listed in
  ``fixed_params``. ``prior`` cannot be combined with ``fit_ranges`` or
  with an analytic Jacobian (``jac``).

  The prior points are part of the fit, but they are not data: they are left
  out of the data, fit and residual plots and of the number of data points
  reported in the results.
