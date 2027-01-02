"""The processes of the installed build run whose pull request is watched.

    python -I _watch_driver.py start  <install> <answers.py> <run arguments...>
    python -I _watch_driver.py worker <install> <answers.py> <run id>
    python -I _watch_driver.py watch  <install> <answers.py> <run id>

The kernel comes from the install alone. The worker is the install's own; only the offline
authors of the build-run tests are put in, and any provider but ``scripted`` stops the step.
"""

import importlib.util
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    mode, install, answers_file, *args = argv
    sys.path.insert(0, install)
    if mode == "watch":
        from kernel.graphs.pr_watch.watcher import start_watching

        start_watching(args[0], install_root=Path(install))
        return 0
    if mode == "start":
        from kernel.graphs import cli

        worker_line = [sys.executable, "-I", "-B", "-X", "utf8", __file__, "worker", install,
                       answers_file]
        return cli.main(args, install_root=Path(install), worker_command=worker_line)
    spec = importlib.util.spec_from_file_location("build_answers", answers_file)
    assert spec is not None and spec.loader is not None, answers_file
    answers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(answers)
    from kernel.graphs import worker
    from kernel.graphs.workspace_steps import models

    answers.install(setattr, [], [], tests="red")
    load = models.load_step_settings

    def scripted_only(*a, **k):
        settings = load(*a, **k)
        assert settings.provider == "scripted", f"a test would call {settings.provider}"
        return settings

    models.load_step_settings = scripted_only
    return worker.main(args, install_root=Path(install))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
