"""Fixed compiler and runtime commands for stdin/stdout interview tasks."""

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from job_privileges import give_to_candidate

CompiledLanguage = Literal["java", "cpp", "go"]
COMPILED_LANGUAGES: tuple[CompiledLanguage, ...] = ("java", "cpp", "go")
JACKSON = os.pathsep.join(f"/usr/share/java/jackson-{part}.jar" for part in ("annotations", "core", "databind"))
JAVA_LIMITS = ["-Xmx256m", "-XX:ActiveProcessorCount=1"]
JAVA_FAST_START = "-XX:TieredStopAtLevel=1"
COMPILE_TIMEOUT = 20.0
GO_CACHE_SEED = Path("/opt/smile-go-cache")
CPP_PRELUDE = Path("/opt/smile-cpp/prelude.hpp")
CPP_PRELUDE_PREFIX = re.compile(
    r"\A[ \t\r\n]*#[ \t]*include[ \t]*<iostream>[ \t]*\r?\n"
    r"[ \t\r\n]*#[ \t]*include[ \t]*<nlohmann/json\.hpp>[ \t]*(?:\r?\n|\Z)"
)


@dataclass(frozen=True)
class Program:
    build: list[str]
    run: list[str]
    env: dict[str, str]
    artifacts: Path

    def prepare_build(self) -> None:
        if "GOCACHE" in self.env and GO_CACHE_SEED.is_dir():
            cache = Path(self.env["GOCACHE"])
            shutil.copytree(GO_CACHE_SEED, cache)
            give_to_candidate(cache, tree=True)


def prepare(language: CompiledLanguage, code: str, workspace: Path) -> Program:
    artifacts = workspace / "build"
    artifacts.mkdir()
    give_to_candidate(artifacts)
    if language == "java":
        return _java_program(code, workspace, artifacts)
    binary = str(artifacts / ("solution.exe" if os.name == "nt" else "solution"))
    if language == "cpp":
        (workspace / "main.cpp").write_text(code, encoding="utf-8")
        # With a leading macro or a different include order, preserve normal preprocessing.
        prelude = ["-include", str(CPP_PRELUDE)] if (
            CPP_PRELUDE_PREFIX.match(code) and CPP_PRELUDE.with_suffix(".hpp.gch").is_file()
        ) else []
        return Program(["g++", "-std=c++20", "-O0", *prelude, "main.cpp", "-o", binary], [binary], {}, artifacts)
    return _go_program(code, workspace, Path(binary))


def _java_program(code: str, workspace: Path, artifacts: Path) -> Program:
    (workspace / "Main.java").write_text(code, encoding="utf-8")
    classpath = os.pathsep.join((str(artifacts), JACKSON))
    return Program(
        ["javac", "-proc:none", "-encoding", "UTF-8", *[f"-J{flag}" for flag in JAVA_LIMITS],
         "-d", str(artifacts), "-cp", classpath, "Main.java"],
        ["java", *JAVA_LIMITS, JAVA_FAST_START, "-Dfile.encoding=UTF-8", "-cp", classpath, "Main"],
        {}, artifacts,
    )


def _go_program(code: str, workspace: Path, binary: Path) -> Program:
    (workspace / "main.go").write_text(code, encoding="utf-8")
    return Program(["go", "build", "-p=1", "-o", str(binary), "main.go"], [str(binary)], {
        "GOCACHE": str(workspace / "go-cache"),
        "GOTMPDIR": str(workspace),
        "GOPATH": "/usr/share/gocode",
        "CGO_ENABLED": "0",
        "GO111MODULE": "off",
        "GOENV": "off",
        "GOTOOLCHAIN": "local",
        "GOPROXY": "off",
        "GOSUMDB": "off",
        "GOMAXPROCS": "1",
    }, binary.parent)
