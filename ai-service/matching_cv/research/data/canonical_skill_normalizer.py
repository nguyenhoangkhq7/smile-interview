"""Canonical Skill Normalizer and Overlap Engine for Stage 6F.3R.

Provides deterministic, auditable canonicalization of skill entities,
preserves semantic distinctness (e.g. C vs C++ vs C#, Java vs JavaScript),
and accurately computes set intersections, Jaccard similarity, and requirement coverage.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, List, Set, Tuple

ENGINEERING_COMPETENCY_ALIASES: dict[str, str] = {
    "data-modelling": "data-modeling",
    "data-model-design": "data-modeling",
    "sql-query-performance": "query-performance",
    "database-query-performance": "query-performance",
    "design-systems": "design-system",
    "core-web-vital": "core-web-vitals",
    "data-quality-check": "data-quality",
    "data-quality-checks": "data-quality",
    "data-quality-assurance": "data-quality",
    "data-quality-validation": "data-quality",
    "data-quality-engineering": "data-quality",
    "ml-model-deployment": "model-deployment",
    "machine-learning-model-deployment": "model-deployment",
    "deploying-models-to-production": "model-deployment",
    "deploying-ml-models-to-production": "model-deployment",
    "productionizing-ml-models": "model-deployment",
    "ml-model-serving": "model-serving",
    "machine-learning-model-serving": "model-serving",
    "serving-ml-models": "model-serving",
    "containerised-deployment": "containerized-deployment",
    "container-based-deployment": "containerized-deployment",
    "containerized-deployment-workflow": "containerized-deployment",
    "containerized-deployment-workflows": "containerized-deployment",
    "containerised-deployment-workflows": "containerized-deployment",
    "microservice": "microservices",
    "indexing-strategies": "indexing",
    "database-indexing": "indexing",
}

DOMAIN_SKILL_ALIASES: dict[str, str] = {
    "payment": "payments",
    "thanh-toán": "payments",
    "thương-mại-điện-tử": "e-commerce",
    "tài-chính-công-nghệ": "fintech",
    "chăm-sóc-sức-khỏe": "healthcare",
}

BILINGUAL_TECH_ALIASES: dict[str, str] = {
    "thuật-toán": "algorithms",
    "giải-thuật": "algorithms",
    "cấu-trúc-dữ-liệu": "data-structures",
    "cơ-sở-dữ-liệu-hướng-tài-liệu": "document-databases",
    "hệ-thống-quản-lý-phiên-bản-phân-tán": "distributed-version-control",
    "công-nghệ-container": "containerization",
    # Vietnamese <-> English core software engineering competencies
    "cơ-sở-dữ-liệu": "databases",
    "csdl": "databases",
    "cơ-sở-dữ-liệu-quan-hệ": "relational-databases",
    "lập-trình-hướng-đối-tượng": "oop",
    "hướng-đối-tượng": "oop",
    "kiểm-thử-đơn-vị": "unit-tests",
    "kiểm-thử-tích-hợp": "integration-tests",
    "kiểm-thử-tự-động": "test-automation",
    "tối-ưu-truy-vấn": "query-optimization",
    "tối-ưu-truy-vấn-sql": "query-optimization",
    "sql-query-optimization": "query-optimization",
    "tối-ưu-hóa-truy-vấn": "query-optimization",
    "hiệu-năng-truy-vấn": "query-performance",
    "hệ-thống-phân-tán": "distributed-systems",
    "bảo-mật-ứng-dụng": "application-security",
    "phân-tích-dữ-liệu": "data-analysis",
    "kỹ-thuật-dữ-liệu": "data-engineering",
    "học-máy": "machine-learning",
    "học-sâu": "deep-learning",
    "xử-lý-ngôn-ngữ-tự-nhiên": "nlp",
    "thị-giác-máy-tính": "computer-vision",
    "quản-lý-dự-án": "project-management",
    "thiết-kế-hệ-thống": "system-design",
    "thiết-kế-cơ-sở-dữ-liệu": "database-design",
    "kiến-trúc-vi-dịch-vụ": "microservices",
    "vi-dịch-vụ": "microservices",
    "tích-hợp-liên-tục": "ci-cd",
    "triển-khai-liên-tục": "ci-cd",
    "quản-lý-mã-nguồn": "version-control",
    "cấu-trúc-dữ-liệu-và-giải-thuật": "data-structures-and-algorithms",
    "điện-toán-đám-mây": "cloud",
    # Modern stack & abbreviation aliases
    "nextjs": "next.js",
    "next-js": "next.js",
    "next.js": "next.js",
    "nestjs": "nestjs",
    "nest-js": "nestjs",
    "nest.js": "nestjs",
    "fastapi": "fastapi",
    "fast-api": "fastapi",
    "express-js": "express",
    "expressjs": "express",
    "express.js": "express",
    "psql": "postgresql",
    "sql-alchemy": "sqlalchemy",
    "sqlalchemy-orm": "sqlalchemy",
    "gh-actions": "github-actions",
    "github-action": "github-actions",
    "gitlab-ci-cd": "gitlab-ci",
    "oauth-2.0": "oauth2",
    "oauth-2": "oauth2",
    "oauth2": "oauth2",
    "json-web-token": "jwt",
    "json-web-tokens": "jwt",
    "jwt": "jwt",
    "grpc": "grpc",
    "flutter": "flutter",
    "dart": "dart",
    "elasticsearch": "elasticsearch",
    "elastic-search": "elasticsearch",
    "rabbitmq": "rabbitmq",
    "rabbit-mq": "rabbitmq",
    "vitest": "vitest",
    "playwright": "playwright",
    "langchain": "langchain",
    "py": "python",
    "apis": "api",
    "thiết-kế-ui-ux": "ui-ux",
    "ui-ux-design": "ui-ux",
    "ux-ui": "ui-ux",
    "thiết-kế-ui": "ui-design",
    "thiết-kế-ux": "ux-design",
}

# Comprehensive alias map to authoritative canonical IDs
CANONICAL_ALIASES: dict[str, str] = {
    **ENGINEERING_COMPETENCY_ALIASES,
    **DOMAIN_SKILL_ALIASES,
    **BILINGUAL_TECH_ALIASES,
    # Node.js
    "node.js": "nodejs",
    "node-js": "nodejs",
    "node js": "nodejs",
    "nodejs": "nodejs",
    # Spring Boot
    "spring-boot": "spring-boot",
    "spring boot": "spring-boot",
    "springboot": "spring-boot",
    "spring": "spring-framework",
    "spring framework": "spring-framework",
    # React
    "react": "react",
    "react.js": "react",
    "reactjs": "react",
    "react js": "react",
    # React variants (STRICTLY DISTINCT)
    "react-native": "react-native",
    "react native": "react-native",
    "reactnative": "react-native",
    "react-query": "react-query",
    "react query": "react-query",
    # Vue / Angular
    "vue": "vue",
    "vue.js": "vue",
    "vuejs": "vue",
    "vue js": "vue",
    "angular": "angular",
    "angular.js": "angular",
    "angularjs": "angular",
    "angular js": "angular",
    # Kubernetes / Cloud
    "k8s": "kubernetes",
    "kubernetes": "kubernetes",
    "aws": "aws",
    "amazon-web-services": "aws",
    "amazon web services": "aws",
    "amazon-aws": "aws",
    "gcp": "gcp",
    "google-cloud": "gcp",
    "google cloud": "gcp",
    "google-cloud-platform": "gcp",
    "google cloud platform": "gcp",
    "azure": "azure",
    "microsoft-azure": "azure",
    "microsoft azure": "azure",
    # CI/CD
    "ci/cd": "ci-cd",
    "ci-cd": "ci-cd",
    "cicd": "ci-cd",
    "ci / cd": "ci-cd",
    "continuous-integration": "ci-cd",
    "continuous integration": "ci-cd",
    # REST API
    "rest-api": "rest-api",
    "rest api": "rest-api",
    "restful-api": "rest-api",
    "restful api": "rest-api",
    "rest-apis": "rest-api",
    "rest apis": "rest-api",
    "restful": "rest-api",
    "rest-api-development": "rest-api",
    "rest api development": "rest-api",
    "restful-api-development": "rest-api",
    "restful api development": "rest-api",
    # AWS Services
    "aws-services": "aws",
    "aws services": "aws",
    # Databases
    "postgresql": "postgresql",
    "postgres": "postgresql",
    "postgre-sql": "postgresql",
    "postgressql": "postgresql",
    "mysql": "mysql",
    "my-sql": "mysql",
    "mongodb": "mongodb",
    "mongo-db": "mongodb",
    "mongo": "mongodb",
    "redis": "redis",
    "sqlite": "sqlite",
    "oracle-database": "oracle-db",
    "oracle database": "oracle-db",
    "oracle db": "oracle-db",
    "sql": "sql",
    "nosql": "nosql",
    "no-sql": "nosql",
    # Programming Languages (STRICTLY DISTINCT)
    "c": "c",
    "c++": "c++",
    "c plus plus": "c++",
    "c-plus-plus": "c++",
    "cplusplus": "c++",
    "cpp": "c++",
    "c#": "c#",
    "c sharp": "c#",
    "c-sharp": "c#",
    "csharp": "c#",
    "f#": "f#",
    "f-sharp": "f#",
    "fsharp": "f#",
    ".net": ".net",
    "dotnet": ".net",
    ".net core": ".net",
    "dotnet core": ".net",
    "asp.net": ".net",
    "asp.net core": ".net",
    "java": "java",
    "javascript": "javascript",
    "js": "javascript",
    "typescript": "typescript",
    "ts": "typescript",
    "python": "python",
    "python3": "python",
    "python 3": "python",
    "golang": "golang",
    "go": "golang",
    "ruby": "ruby",
    "ruby on rails": "ruby-on-rails",
    "rails": "ruby-on-rails",
    "php": "php",
    "scala": "scala",
    "kotlin": "kotlin",
    "swift": "swift",
    "rust": "rust",
    # State Management & Libraries (STRICTLY DISTINCT)
    "redux": "redux",
    "redux-toolkit": "redux-toolkit",
    "mobx": "mobx",
    "graphql": "graphql",
    "apollo": "apollo-graphql",
    "tailwind": "tailwind-css",
    "tailwind-css": "tailwind-css",
    "tailwindcss": "tailwind-css",
    "bootstrap": "bootstrap",
    "html": "html",
    "html5": "html",
    "css": "css",
    "css3": "css",
    "sass": "sass",
    "scss": "sass",
    # DevOps / Infrastructure
    "docker": "docker",
    "terraform": "terraform",
    "ansible": "ansible",
    "jenkins": "jenkins",
    "git": "git",
    "github": "github",
    "gitlab": "gitlab",
    "linux": "linux",
    "unix": "unix",
    # Big Data & ML
    "kafka": "kafka",
    "apache-kafka": "kafka",
    "apache kafka": "kafka",
    "spark": "apache-spark",
    "apache-spark": "apache-spark",
    "apache spark": "apache-spark",
    "airflow": "apache-airflow",
    "apache-airflow": "apache-airflow",
    "apache airflow": "apache-airflow",
    "hadoop": "hadoop",
    "apache-hadoop": "hadoop",
    "snowflake": "snowflake",
    "bigquery": "bigquery",
    "databricks": "databricks",
    "dbt": "dbt",
    "pytorch": "pytorch",
    "tensorflow": "tensorflow",
    "scikit-learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "pandas": "pandas",
    "numpy": "numpy",
    # BI & Analytics
    "tableau": "tableau",
    "tableau-desktop": "tableau",
    "tableau desktop": "tableau",
    "tableau-server": "tableau",
    "tableau server": "tableau",
    "power-bi": "power-bi",
    "power bi": "power-bi",
    "powerbi": "power-bi",
    # Testing
    "selenium": "selenium",
    "cypress": "cypress",
    "junit": "junit",
    "pytest": "pytest",
}

# Preserve Unicode letters/numbers so Vietnamese skill IDs retain their words.
SAFE_CHAR_REGEX = re.compile(r"[^\w+#.\-]+|_+")
CONSECUTIVE_HYPHENS_REGEX = re.compile(r"-{2,}")


def normalize_canonical_skill(skill: Any) -> str:
    """Normalize a skill mention into a stable, canonical skill identifier.

    Invariants:
    - Unicode NFKC normalization and lowercased.
    - Preserves semantic distinctions: 'c' != 'c++' != 'c#', 'java' != 'javascript',
      'redis' != 'redux', 'sql' != 'nosql', 'react' != 'react-query'.
    - Maps common abbreviations/aliases (k8s -> kubernetes, aws -> aws, ci/cd -> ci-cd).
    """
    if skill is None:
        return ""
    if not isinstance(skill, str):
        skill = str(skill)

    # 1. Unicode NFKC normalization
    text = unicodedata.normalize("NFKC", skill).strip()
    if not text:
        return ""

    # 2. Lowercase / casefold
    lower = text.casefold()

    # 3. Check alias dictionary directly
    if lower in CANONICAL_ALIASES:
        return CANONICAL_ALIASES[lower]

    # 4. Standard clean: replace slashes and underscores with hyphens
    cleaned = lower.replace("/", "-").replace("_", "-")

    # If it now matches alias dictionary
    if cleaned in CANONICAL_ALIASES:
        return CANONICAL_ALIASES[cleaned]

    # 5. Remove unwanted punctuation while preserving +, #, ., -
    cleaned = SAFE_CHAR_REGEX.sub("-", cleaned)
    cleaned = CONSECUTIVE_HYPHENS_REGEX.sub("-", cleaned).strip("-")

    # Re-check alias dictionary
    if cleaned in CANONICAL_ALIASES:
        return CANONICAL_ALIASES[cleaned]

    return cleaned


def compute_canonical_overlap(
    cv_skills: Iterable[Any] | None,
    jd_skills: Iterable[Any] | None,
) -> Tuple[int, float, float, List[str]]:
    """Compute deterministic canonical skill overlap metrics.

    Args:
        cv_skills: Sequence of CV skill strings or objects with 'skill_id'.
        jd_skills: Sequence of JD skill strings or objects with 'skill_id'.

    Returns:
        Tuple containing:
            1. overlap_count (int): Number of overlapping canonical skills.
            2. jaccard_index (float): len(intersection) / len(union).
            3. jd_coverage (float): len(intersection) / len(jd_skills).
            4. overlapping_skills (List[str]): Sorted canonical skill identifiers.
    """
    def _extract_canonical_set(skills: Iterable[Any] | None) -> Set[str]:
        if not skills:
            return set()
        cset = set()
        for s in skills:
            if isinstance(s, dict):
                s_str = s.get("skill_id") or s.get("name") or ""
            else:
                s_str = str(s)
            canon = normalize_canonical_skill(s_str)
            if canon:
                cset.add(canon)
        return cset

    cv_set = _extract_canonical_set(cv_skills)
    jd_set = _extract_canonical_set(jd_skills)

    if not cv_set or not jd_set:
        return 0, 0.0, 0.0, []

    intersection = cv_set.intersection(jd_set)
    union = cv_set.union(jd_set)

    overlap_count = len(intersection)
    jaccard_index = round(overlap_count / len(union), 4) if union else 0.0
    jd_coverage = round(overlap_count / len(jd_set), 4) if jd_set else 0.0
    overlapping_skills = sorted(list(intersection))

    return overlap_count, jaccard_index, jd_coverage, overlapping_skills
