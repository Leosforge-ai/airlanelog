import subprocess
import sys


def test_import_keeps_dataframe_dependencies_unloaded():
    # Isolate the import from pytest plugins and other tests.
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            (
                "import sys, airlanelog\n"
                "assert 'pandas' not in sys.modules\n"
                "assert 'pyarrow' not in sys.modules"
            ),
        ],
        check=True,
    )
