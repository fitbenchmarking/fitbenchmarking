"""
This is the main entry point into the FitBenchmarking software package.
For more information on usage type fitbenchmarking --help
or for more general information, see the online docs at
docs.fitbenchmarking.com.
"""

import argparse
import glob
import inspect
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

import fitbenchmarking
from fitbenchmarking.cli.checkpoint_handler import generate_report
from fitbenchmarking.cli.exception_handler import exception_handler
from fitbenchmarking.core.fitting_benchmarking import Fit
from fitbenchmarking.core.results_output import (
    create_index_page,
    open_browser,
    save_results,
)
from fitbenchmarking.utils.checkpoint import Checkpoint
from fitbenchmarking.utils.exceptions import NoResultsError
from fitbenchmarking.utils.log import get_logger, setup_logger
from fitbenchmarking.utils.options import find_options_file

LOGGER = get_logger()


def get_parser():
    """
    Creates and returns a parser for the args.

    :return: configured argument parser
    :rtype: argparse.ArgParser
    """

    epilog = """Usage Examples:

    $ fitbenchmarking
    $ fitbenchmarking -p examples/benchmark_problems/NIST/*
    $ fitbenchmarking -o examples/options_template.ini \
    -p examples/benchmark_problems/CUTEst \
    examples/benchmark_problems/NIST/low_difficulty

Runtimes for these usage examples are approximately \
75, 200 and 90 seconds respectively (on an i7 core laptop \
with 32GB RAM).

The progress bar output format is:

(Percentage complete) |█▋        | (Number of items iterated \
over total number of items) [(elapsed time) < (remaining time), \
 (iterations per second)]

For example:

11%|█▋        | 1/9 [00:18<02:25, 18.18s/Benchmark problem]


Please note that the third listed example assumes that \
Fitbenchmarking has been installed with a number of pip \
installable fitting software packages. For more information \
on installing these packages, please see the Installation pages \
of the Fitbenchmarking docs. """

    parser = argparse.ArgumentParser(
        prog="FitBenchmarking",
        add_help=True,
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    root = Path(inspect.getfile(fitbenchmarking)).parent

    parser.add_argument(
        "-o",
        "--options-file",
        metavar="OPTIONS_FILE",
        default="",
        help="The path to a %(prog)s options file.",
    )
    parser.add_argument(
        "-p",
        "--problem_sets",
        nargs="+",
        default=[
            root.joinpath("benchmark_problems", "NIST", "average_difficulty")
        ],
        help="Paths to directories containing problem sets.",
    )
    parser.add_argument(
        "-r",
        "--results_dir",
        metavar="RESULTS_DIR",
        default="",
        help="The directory to store resulting files in.",
    )
    parser.add_argument(
        "-d",
        "--debug-mode",
        default=False,
        action="store_true",
        help="Enable debug mode (prints traceback).",
    )
    parser.add_argument(
        "-n",
        "--num_runs",
        metavar="NUM_RUNS",
        type=int,
        default=0,
        help="Set the number of runs to average each fit over.",
    )
    parser.add_argument(
        "-a",
        "--algorithm_type",
        metavar="ALGORITHM_TYPE",
        nargs="+",
        type=str,
        default=[],
        help=(
            "Select what type of algorithm is used within a specific software."
        ),
    )
    parser.add_argument(
        "-s",
        "--software",
        metavar="SOFTWARE",
        nargs="+",
        type=str,
        default=[],
        help="Select the fitting software to benchmark.",
    )
    parser.add_argument(
        "-j",
        "--jac_method",
        metavar="JAC_METHOD",
        nargs="+",
        type=str,
        default=[],
        help="Set the Jacobian to be used.",
    )
    parser.add_argument(
        "-c",
        "--cost_func_type",
        metavar="COST_FUNC_TYPE",
        nargs="+",
        type=str,
        default=[],
        help="Set the cost functions to be used for the given data.",
    )
    parser.add_argument(
        "-rt",
        "--runtime_metric",
        metavar="RUNTIME_METRIC",
        choices=[
            "mean",
            "minimum",
            "maximum",
            "first",
            "median",
            "harmonic",
            "trim",
        ],
        type=str,
        default="",
        help="Set the metric for the runtime.",
    )

    parser.add_argument(
        "--port",
        metavar="PORT",
        type=int,
        default=0,
        help="Set the port for Dash.",
    )

    parser.add_argument(
        "--ip_address",
        metavar="IP_ADDRESS",
        type=str,
        default="",
        help="Set the ip address for Dash.",
    )

    make_plots_group = parser.add_mutually_exclusive_group()
    make_plots_group.add_argument(
        "--make_plots",
        action="store_true",
        help=(
            "Use this option if you have decided to create plots "
            "during runtime."
        ),
    )
    make_plots_group.add_argument(
        "--dont_make_plots",
        action="store_true",
        help=(
            "Use this option if you have decided not to create plots "
            "during runtime."
        ),
    )

    results_browser_group = parser.add_mutually_exclusive_group()
    results_browser_group.add_argument(
        "--results_browser",
        action="store_true",
        help=(
            "Use this option if you have decided to "
            "open a browser window to show the results "
            "of a fit benchmark."
        ),
    )
    results_browser_group.add_argument(
        "--no_results_browser",
        action="store_true",
        help=(
            "Use this option if you have decided not to "
            "open a browser window to show the results "
            "of a fit benchmark."
        ),
    )

    pbar_group = parser.add_mutually_exclusive_group()
    pbar_group.add_argument(
        "--pbar",
        action="store_true",
        help=(
            "Use this option if you would like to "
            "see the progress bar during runtime."
        ),
    )
    pbar_group.add_argument(
        "--no_pbar",
        action="store_true",
        help=(
            "Use this option if you do not want to "
            "see the progress bar during runtime."
        ),
    )

    parser.add_argument(
        "--run_name",
        metavar="RUN_NAME",
        default="",
        help=(
            "Use this option if you would like to "
            "prefix the html title of results pages."
        ),
    )

    parser.add_argument(
        "-m",
        "--comparison_mode",
        metavar="COMPARISON_MODE",
        default="",
        help="Select the mode for displaying values in the resulting table.",
    )
    parser.add_argument(
        "-t",
        "--table_type",
        metavar="TABLE_TYPE",
        nargs="+",
        type=str,
        default=[],
        help="Select the type of table to be produced in FitBenchmarking.",
    )
    parser.add_argument(
        "-f",
        "--logging_file_name",
        metavar="LOGGING_FILE_NAME",
        default="",
        help="Specify the file path to write the logs to.",
    )

    append_log_group = parser.add_mutually_exclusive_group()
    append_log_group.add_argument(
        "--append_log",
        action="store_true",
        help=(
            "Use this option if you have decided to "
            "log in append mode. If append mode is active, "
            "the log file will be extended with each "
            "subsequent run."
        ),
    )
    append_log_group.add_argument(
        "--overwrite_log",
        action="store_true",
        help=(
            "Use this option if you have decided not to "
            "log in append mode. If append mode is not active, "
            "the log will be cleared after each run."
        ),
    )

    parser.add_argument(
        "-l",
        "--level",
        metavar="LEVEL",
        default="",
        help=(
            "Specify the minimum level of logging to display "
            "on console during runtime. Can be any of: "
            "NOTSET, DEBUG, INFO, WARNING, ERROR, CRITICAL ."
        ),
    )
    parser.add_argument(
        "-e",
        "--external_output",
        metavar="EXTERNAL_OUTPUT",
        default="",
        help=(
            "Select the amount of information displayed from third-parties. "
            "Can be any of: display, log_only, debug."
        ),
    )

    parser.add_argument(
        "--load_checkpoint",
        default=False,
        action="store_true",
        help=(
            "Load results from the checkpoint and generate "
            "reports. Will not run any new tests."
        ),
    )

    run_dash_group = parser.add_mutually_exclusive_group()
    run_dash_group.add_argument(
        "--run_dash",
        action="store_true",
        help=(
            "Use this option if you have decided to run dash for "
            "interactive plots."
        ),
    )
    run_dash_group.add_argument(
        "--dont_run_dash",
        action="store_true",
        help=(
            "Use this option if you have decided not to "
            "run dash for interactive plots."
        ),
    )

    jacobian_check_group = parser.add_mutually_exclusive_group()
    jacobian_check_group.add_argument(
        "--check_jacobian",
        action="store_true",
        help=(
            "Use this option to check the jacobian against "
            "a finite difference approximation."
        ),
    )
    jacobian_check_group.add_argument(
        "--dont_check_jacobian",
        action="store_true",
        help=(
            "Use this option if you have decided not to check the jacobian."
        ),
    )
    return parser


def parse_options_from_cli(args: argparse.Namespace) -> dict:
    """
    parse the command line options, and apply any options which should override
    the options file or default options.
    :param args: The command line arguments.
    :type args: argparse.Namespace

    :return: A dictionary of options to be used in the benchmarking run.
    :rtype: dict
    """

    # Dictionary of options which can be set via argparse
    # rather than from an ini file or from the default options
    options_dictionary = {
        "results_dir": args.results_dir,
        "num_runs": args.num_runs,
        "algorithm_type": args.algorithm_type,
        "software": args.software,
        "jac_method": args.jac_method,
        "cost_func_type": args.cost_func_type,
        "comparison_mode": args.comparison_mode,
        "table_type": args.table_type,
        "file_name": args.logging_file_name,
        "level": args.level,
        "external_output": args.external_output,
        "run_name": args.run_name,
        "runtime_metric": args.runtime_metric,
        "port": args.port,
        "ip_address": args.ip_address,
    }
    # Check if make_plots in options.py should be overridden, and if so,
    # add to options_dictionary
    if args.make_plots:
        options_dictionary["make_plots"] = True
    elif args.dont_make_plots:
        options_dictionary["make_plots"] = False

    # Check if results_browser in options.py should be overridden, and if so,
    # add to options_dictionary
    if args.results_browser:
        options_dictionary["results_browser"] = True
    elif args.no_results_browser:
        options_dictionary["results_browser"] = False

    # Check if run_dash in options.py should be overridden, and if so,
    # add to options_dictionary
    if args.run_dash:
        options_dictionary["run_dash"] = True
    elif args.dont_run_dash:
        options_dictionary["run_dash"] = False

    # Check if check_jacobian in options.py should be overridden, and if so,
    # add to options_dictionary
    if args.check_jacobian:
        options_dictionary["check_jacobian"] = True
    elif args.dont_check_jacobian:
        options_dictionary["check_jacobian"] = False

    # Check if benchmark in options.py should be overridden, and if so,
    # add to options_dictionary
    if args.pbar:
        options_dictionary["pbar"] = True
    elif args.no_pbar:
        options_dictionary["pbar"] = False

    # Check if log_append in options.py should be overridden, and if so,
    # add to options_dictionary
    if args.append_log:
        options_dictionary["append"] = True
    elif args.overwrite_log:
        options_dictionary["append"] = False
    return options_dictionary


@exception_handler
def run(problem_sets, additional_options=None, options_file="", debug=False):
    """
    Run benchmarking for the problems sets and options file given.
    Opens a webbrowser to the results_index after fitting.

    :param problem_sets: The paths to directories containing problem_sets.
    :type problem_sets: list of str
    :param additional_options: A dictionary of options input by the
                               user into the command line.
    :type additional_options: dict
    :param options_file: The path to an options file, defaults to ''.
    :type options_file: str, optional
    :param debug: Enable debugging output.
    :type debug: bool
    """
    # additional_options is initialied to an empty dict if no value is given
    if additional_options is None:
        additional_options = {}

    # Find the options file
    current_path = os.path.abspath(os.path.curdir)
    options = find_options_file(options_file, additional_options)

    setup_logger(
        log_file=options.log_file,
        append=options.log_append,
        level=options.log_level,
    )

    with NamedTemporaryFile(suffix=".ini", mode="w", delete=False) as opt_file:
        options.write_to_stream(opt_file)
        opt_file_name = opt_file.name

    LOGGER.debug("The options file used is as follows:")
    with open(opt_file_name, encoding="utf-8") as f:
        for line in f:
            LOGGER.debug(line.replace("\n", ""))
    os.remove(opt_file_name)

    group_labels = []
    result_dir = []
    pp_dfs_all_prob_sets = {}
    cp = Checkpoint(options=options)
    results = {}
    try:
        for sub_dir in problem_sets:
            # Create full path for the directory that holds a group of
            # problem definition files
            data_dir = os.path.join(current_path, sub_dir)

            test_data = glob.glob(data_dir + "/*.*")

            if not test_data:
                LOGGER.warning("Problem set %s not found", data_dir)
                continue

            # generate group label/name used for problem set
            try:
                with open(
                    os.path.join(data_dir, "META.txt"), encoding="utf-8"
                ) as f:
                    label = f.readline().strip("\n")
            except OSError:
                label = sub_dir.replace("/", "_")

            LOGGER.info(
                "Running the benchmarking on the %s problem set", label
            )
            fit = Fit(
                options=options,
                data_dir=data_dir,
                label=label,
                checkpointer=cp,
            )
            results, failed_problems, unselected_minimizers = fit.benchmark()

            # If a result has error flag 4 then the result contains dummy
            # values, if this is the case for all results then output should
            # not be produced as results tables won't show meaningful values.
            all_dummy_results_flag = True
            for result in results:
                if result.error_flag != 4:
                    all_dummy_results_flag = False
                    break

            # If the results are an empty list then this means that all
            # minimizers raise an exception and the tables will produce
            # errors if they run for that problem set.
            if not results or all_dummy_results_flag:
                message = (
                    "\nWARNING: \nThe user chosen options and/or problem "
                    " setup resulted in all minimizers and/or parsers "
                    "raising an exception. Because of this, results for "
                    f"the {label} problem set will not be displayed. "
                    "Please see the logs for more detail on why this is "
                    "the case."
                )
                LOGGER.warning(message)
            else:
                LOGGER.info("Producing output for the %s problem set", label)
                # Display the runtime and accuracy results in a table
                group_results_dir, pp_dfs = save_results(
                    group_name=label,
                    results=results,
                    options=options,
                    failed_problems=failed_problems,
                    unselected_minimizers=unselected_minimizers,
                    config=cp.config,
                    skipped_problems=fit.skipped_problems,
                )

                pp_dfs_all_prob_sets[label] = pp_dfs

                LOGGER.info(
                    "Completed benchmarking for %s problem set", sub_dir
                )
                group_results_dir = os.path.relpath(
                    path=group_results_dir, start=options.results_dir
                )
                result_dir.append(group_results_dir)
                group_labels.append(label)

    finally:
        cp.finalise()

    # Check result_dir is non empty before producing output
    if not result_dir:
        message = (
            "The user chosen options and/or problem setup resulted in "
            "all minimizers and/or parsers raising an exception. "
            "For more detail on what caused this, please see the "
            "above logs before reviewing your options setup "
            "and/or problem set then re-run FitBenchmarking"
        )
        raise NoResultsError(message)

    if additional_options["results_dir"] == "":
        LOGGER.info(
            "\nINFO:\nThe FitBenchmarking results will be placed "
            "into the folder:\n\n   %s\n\nTo change this use the "
            "-r or --results_dir optional command line argument. "
            "You can also set 'results_dir' in an options file.",
            options.results_dir,
        )
    index_page = create_index_page(options, group_labels, result_dir)
    open_browser(index_page, options, pp_dfs_all_prob_sets, results=results)


def main():
    """
    Entry point to be exposed as the `fitbenchmarking` command.
    """
    parser = get_parser()
    args = parser.parse_args(sys.argv[1:])

    if len(sys.argv) == 1:
        if not args.problem_sets[0].exists():
            LOGGER.error(
                "The default problem set has either been "
                "deleted or moved. Please specify a file "
                "path to a different problem set with the "
                "-p option."
            )
            sys.exit(1)
        LOGGER.info(
            "Running NIST average_difficulty problem set "
            "with scipy minimizers \n"
        )

    options_dictionary = parse_options_from_cli(args)

    if args.load_checkpoint:
        generate_report(
            options_file=args.options_file,
            additional_options=options_dictionary,
            debug=args.debug_mode,
        )
    else:
        run(
            problem_sets=args.problem_sets,
            options_file=args.options_file,
            debug=args.debug_mode,
            additional_options=options_dictionary,
        )


if __name__ == "__main__":
    main()
