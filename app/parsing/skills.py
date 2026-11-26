"""Skill ontology and normaliser.

Maps surface forms ("k8s", "Kubernetes", "EKS cluster") to one canonical skill id so that
different wording of the same experience is not lost. Each canonical skill also carries
'implied_by' phrases: evidence written as an activity rather than a keyword.
"""
import re

# canonical id -> (display name, aliases, implied-by phrases)
ONTOLOGY = {
    "python": ("Python", ["python", "python3", "py"], ["django", "flask", "fastapi", "pandas"]),
    "java": ("Java", ["java", "jvm", "java ee"], ["spring boot"]),
    "javascript": ("JavaScript", ["javascript", "js", "ecmascript", "es6"], []),
    "typescript": ("TypeScript", ["typescript", "ts"], []),
    "go": ("Go", ["go", "golang", "go lang"], []),
    "csharp": ("C#", ["c#", "csharp", ".net", "dotnet", "asp.net"], []),
    "cpp": ("C++", ["c++", "cpp"], []),
    "sql": ("SQL", ["sql", "postgresql", "postgres", "mysql", "t-sql", "sqlite"], ["relational database", "wrote queries"]),
    "nosql": ("NoSQL", ["nosql", "mongodb", "mongo", "dynamodb", "cassandra", "redis"], []),
    "react": ("React", ["react", "react.js", "reactjs", "next.js", "nextjs"], ["jsx components", "hooks"]),
    "angular": ("Angular", ["angular", "angularjs"], []),
    "vue": ("Vue", ["vue", "vue.js", "vuejs", "nuxt"], []),
    "html_css": ("HTML/CSS", ["html", "css", "html5", "css3", "sass", "tailwind"], ["responsive layouts"]),
    "node": ("Node.js", ["node", "node.js", "nodejs", "express", "express.js"], []),
    "django": ("Django", ["django"], []),
    "spring": ("Spring", ["spring", "spring boot"], []),
    "rest_api": ("REST APIs", ["rest", "restful", "rest api", "rest apis", "openapi"],
                 ["designed apis", "api development", "http endpoints", "web services"]),
    "graphql": ("GraphQL", ["graphql", "apollo"], []),
    "microservices": ("Microservices", ["microservices", "microservice", "service-oriented"], ["split the monolith"]),
    "docker": ("Docker", ["docker", "containers", "containerization", "dockerfile"], ["containerised", "containerized"]),
    "kubernetes": ("Kubernetes", ["kubernetes", "k8s", "eks", "gke", "aks", "helm"],
                   ["container orchestration", "orchestrated containers"]),
    "aws": ("AWS", ["aws", "amazon web services", "ec2", "s3", "lambda", "cloudformation"], []),
    "azure": ("Azure", ["azure", "microsoft azure"], []),
    "gcp": ("GCP", ["gcp", "google cloud", "bigquery"], []),
    "terraform": ("Terraform", ["terraform", "infrastructure as code", "iac", "pulumi"], []),
    "ci_cd": ("CI/CD", ["ci/cd", "cicd", "jenkins", "github actions", "gitlab ci", "continuous integration"],
              ["automated the release pipeline", "build pipelines", "deployment pipeline"]),
    "linux": ("Linux", ["linux", "bash", "shell scripting", "unix"], []),
    "monitoring": ("Monitoring", ["prometheus", "grafana", "datadog", "observability", "monitoring"], ["on-call", "alerting"]),
    "machine_learning": ("Machine Learning", ["machine learning", "ml", "scikit-learn", "sklearn", "xgboost"],
                         ["trained models", "predictive models", "classification models", "regression models"]),
    "deep_learning": ("Deep Learning", ["deep learning", "neural networks", "pytorch", "tensorflow", "keras", "cnn", "transformers"], []),
    "nlp": ("NLP", ["nlp", "natural language processing", "text classification", "named entity recognition", "llm", "llms"],
            ["language models", "text mining"]),
    "computer_vision": ("Computer Vision", ["computer vision", "opencv", "image classification", "object detection"], []),
    "mlops": ("MLOps", ["mlops", "mlflow", "kubeflow", "model deployment", "feature store"], ["served models in production"]),
    "statistics": ("Statistics", ["statistics", "statistical analysis", "a/b testing", "hypothesis testing", "regression analysis"], ["experiment design"]),
    "data_analysis": ("Data Analysis", ["data analysis", "pandas", "numpy", "excel", "data analytics"], ["analysed datasets", "analyzed datasets"]),
    "data_viz": ("Data Visualisation", ["tableau", "power bi", "powerbi", "looker", "data visualization", "data visualisation", "matplotlib"], ["dashboards"]),
    "spark": ("Spark", ["spark", "pyspark", "databricks", "hadoop"], ["big data"]),
    "etl": ("ETL", ["etl", "elt", "airflow", "dbt", "data pipelines", "data pipeline"], ["ingestion jobs"]),
    "android": ("Android", ["android", "kotlin"], []),
    "ios": ("iOS", ["ios", "swift", "swiftui", "objective-c"], []),
    "flutter": ("Flutter", ["flutter", "dart"], []),
    "react_native": ("React Native", ["react native"], []),
    "testing": ("Testing", ["unit testing", "pytest", "junit", "jest", "tdd", "test automation", "selenium", "cypress"], ["wrote tests", "test suites"]),
    "security": ("Security", ["security", "owasp", "penetration testing", "pentest", "siem", "vulnerability assessment", "iso 27001"], ["threat modelling", "threat modeling"]),
    "networking": ("Networking", ["networking", "tcp/ip", "firewalls", "vpn", "dns"], []),
    "figma": ("Figma", ["figma", "sketch", "adobe xd"], ["wireframes", "prototypes"]),
    "ux_research": ("UX Research", ["ux research", "user research", "usability testing", "user interviews"], []),
    "agile": ("Agile", ["agile", "scrum", "kanban", "jira", "sprint planning"], []),
    "product_management": ("Product Management", ["product management", "product roadmap", "roadmap", "product strategy", "okrs"], ["prioritised the backlog", "prioritized the backlog"]),
    "accounting": ("Accounting", ["accounting", "ifrs", "gaap", "bookkeeping", "quickbooks", "reconciliation"], []),
    "recruiting": ("Recruiting", ["recruiting", "talent acquisition", "sourcing", "onboarding"], []),
    "communication": ("Communication", ["communication", "stakeholder management", "presentation skills"], []),
    "leadership": ("Leadership", ["leadership", "team lead", "mentoring", "mentored", "people management"], ["led a team"]),
    "git": ("Git", ["git", "github", "gitlab", "version control"], []),
}

_ALIAS = {}
for cid, (_, aliases, implied) in ONTOLOGY.items():
    for a in aliases:
        _ALIAS.setdefault(a.lower(), cid)
    for p in implied:
        _ALIAS.setdefault(p.lower(), cid)

# Single-letter / tiny aliases that are too ambiguous to match in free text
_AMBIGUOUS = {"go", "ts", "js", "ml", "py", "r", "c"}
_SORTED_ALIASES = sorted(_ALIAS, key=len, reverse=True)
_PATTERN = re.compile(
    r"(?<![A-Za-z0-9+#.])(" + "|".join(re.escape(a) for a in _SORTED_ALIASES) + r")(?![A-Za-z0-9+#])",
    re.IGNORECASE,
)


def display(cid: str) -> str:
    return ONTOLOGY.get(cid, (cid,))[0]


def normalise(term: str):
    """Return canonical id for a single surface term, or None."""
    return _ALIAS.get(term.strip().lower())


def find_skills(text: str, strict_ambiguous: bool = True):
    """Find skill mentions. Returns list of dicts {skill, surface, start, end, kind}.

    kind = 'alias' for an explicit keyword, 'implied' for an activity phrase.
    Ambiguous short aliases (go, ml, ts...) only count when written in a skills list context
    (comma/pipe separated) or in upper-case (ML), to avoid matching the English word 'go'.
    """
    out = []
    for m in _PATTERN.finditer(text):
        surface = m.group(1)
        key = surface.lower()
        cid = _ALIAS[key]
        if strict_ambiguous and key in _AMBIGUOUS:
            before = text[max(0, m.start() - 2):m.start()]
            after = text[m.end():m.end() + 2]
            listy = any(c in before + after for c in ",|•;:/")
            if not (listy or surface.isupper() and key == "ml"):
                continue
        implied = any(key == p.lower() for p in ONTOLOGY[cid][2])
        out.append({"skill": cid, "surface": surface, "start": m.start(), "end": m.end(),
                    "kind": "implied" if implied else "alias"})
    return out


def skill_set(text: str):
    return {m["skill"] for m in find_skills(text)}


def expand_query_terms(skills):
    """Return the aliases of the given canonical skills (used for query expansion)."""
    terms = []
    for s in skills:
        if s in ONTOLOGY:
            terms.extend(a for a in ONTOLOGY[s][1] if a not in _AMBIGUOUS)
    return terms
