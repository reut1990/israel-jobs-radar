"""The skill list used to tag jobs, and the matcher that finds skills in a description.

Each skill has a display name and the spellings that count as it (lower case,
matched as whole words; Hebrew spellings included where they are common). Short
names that are also ordinary words (Go, R, C, Excel ...) are matched only as
written, in capitals, so "go to market" is not Go.
"""
from __future__ import annotations

import re

# display name -> extra spellings (the display name itself always counts)
SKILLS: dict[str, list[str]] = {
    # Languages
    "Python": [], "Java": [], "JavaScript": ["js", "ecmascript"], "TypeScript": ["ts"],
    "C++": ["cpp", "c/c++"], "C#": ["c sharp"], "Go": ["golang", "go lang"], "Rust": [], "Kotlin": [], "Swift": [],
    "Objective-C": ["objective c"], "Scala": [], "Ruby": [], "PHP": [], "Perl": [], "Bash": ["shell scripting"],
    "PowerShell": [], "SQL": ["t-sql", "pl/sql"], "MATLAB": [], "Elixir": [], "Dart": [], "Lua": [], "Haskell": [],
    "Verilog": ["systemverilog", "system verilog"], "VHDL": [], "Assembly": ["assembler"], "Solidity": [],
    # Frontend
    "React": ["react.js", "reactjs"], "React Native": [], "Angular": ["angularjs"], "Vue": ["vue.js", "vuejs"],
    "Next.js": ["nextjs"], "Svelte": [], "Redux": [], "HTML": ["html5"], "CSS": ["css3", "sass", "scss", "less"],
    "Tailwind": ["tailwindcss"], "Webpack": [], "Flutter": [], "jQuery": [], "GraphQL": [],
    # Backend / frameworks
    "Node.js": ["nodejs", "node js"], "Express": ["express.js"], "NestJS": ["nest.js"], "Django": [], "Flask": [],
    "FastAPI": [], "Spring Boot": ["spring framework", "springboot", "spring mvc"], ".NET": ["dotnet", "asp.net", ".net core"],
    "Ruby on Rails": ["rails"], "Laravel": [], "gRPC": [], "REST APIs": ["rest api", "restful", "rest apis"],
    "Microservices": ["microservice", "micro-services"],
    # Data & AI
    "Machine Learning": ["ml", "machine-learning"], "Deep Learning": [], "LLMs": ["llm", "large language models",
    "large language model", "genai", "generative ai", "gen ai"], "NLP": ["natural language processing"],
    "Computer Vision": ["cv"], "PyTorch": [], "TensorFlow": [], "Keras": [], "scikit-learn": ["sklearn"],
    "Pandas": [], "NumPy": [], "Spark": ["pyspark", "apache spark"], "Hadoop": [], "Kafka": ["apache kafka"],
    "Airflow": ["apache airflow"], "dbt": [], "Snowflake": [], "BigQuery": [], "Redshift": [], "Databricks": [],
    "ETL": ["elt"], "Data Warehouse": ["data warehousing", "dwh"], "Tableau": [], "Power BI": ["powerbi"],
    "Looker": [], "Statistics": ["statistical analysis", "statistical modeling"], "A/B Testing": ["ab testing",
    "a/b tests", "experimentation"], "RAG": ["retrieval augmented generation"], "MLOps": [], "LangChain": [],
    "Hugging Face": ["huggingface"], "OpenCV": [], "CUDA": [], "Data Analysis": ["data analytics"],
    # Databases
    "PostgreSQL": ["postgres"], "MySQL": [], "MongoDB": ["mongo"], "Redis": [], "Elasticsearch": ["elastic search",
    "opensearch"], "Cassandra": [], "DynamoDB": [], "Oracle": [], "SQL Server": ["mssql", "ms sql"], "ClickHouse": [],
    "NoSQL": [],
    # Cloud & DevOps
    "AWS": ["amazon web services"], "Azure": ["microsoft azure"], "GCP": ["google cloud", "google cloud platform"],
    "Kubernetes": ["k8s"], "Docker": ["containers"], "Terraform": [], "Ansible": [], "Helm": [], "Jenkins": [],
    "GitHub Actions": [], "GitLab CI": ["gitlab"], "CI/CD": ["ci / cd", "continuous integration"], "Linux": ["unix"],
    "Prometheus": [], "Grafana": [], "Datadog": [], "Serverless": ["lambda", "aws lambda"], "Networking": ["tcp/ip",
    "network protocols"], "Git": [], "Argo CD": ["argocd"], "Observability": ["monitoring"],
    # Security
    "Cybersecurity": ["cyber security", "information security", "infosec", "אבטחת מידע", "סייבר"],
    "Penetration Testing": ["pen testing", "pentesting", "penetration test"], "SIEM": [], "SOC": [],
    "Network Security": [], "Cloud Security": [], "Application Security": ["appsec"], "Vulnerability Research": [],
    "Reverse Engineering": [], "Malware Analysis": [], "IAM": ["identity and access management"], "Cryptography": [],
    "Incident Response": [],
    # Embedded, hardware, chips
    "Embedded": ["embedded systems", "embedded software", "firmware"], "RTOS": [], "Linux Kernel": ["kernel"],
    "FPGA": [], "ASIC": [], "RTL": [], "Verification": ["uvm", "design verification"], "Analog Design": ["analog"],
    "PCB": ["pcb design"], "RF": [], "DSP": ["signal processing"], "Physical Design": [], "Altium": [],
    "SolidWorks": [], "AutoCAD": [], "CAD": [], "Mechanical Engineering": ["mechanical design"], "Robotics": ["ros"],
    "Optics": ["electro-optics", "electro optics"], "Semiconductors": ["semiconductor"], "Electronics": [],
    "Automotive": ["autosar"], "PLC": [], "Control Systems": ["control theory"],
    # Mobile & QA
    "iOS": [], "Android": [], "QA Automation": ["test automation", "automation testing"], "Selenium": [],
    "Cypress": [], "Playwright": [], "Appium": [], "Manual Testing": ["manual qa"], "Performance Testing": ["jmeter",
    "load testing"], "Unit Testing": ["tdd", "jest", "pytest", "junit"],
    # Product, design, project
    "Product Management": ["product manager", "product strategy", "roadmap"], "Agile": ["scrum", "kanban"],
    "Jira": [], "Figma": [], "Sketch": [], "Adobe Creative Suite": ["photoshop", "illustrator", "after effects",
    "indesign", "adobe creative cloud"], "UX Research": ["user research", "usability testing"],
    "UI/UX Design": ["ux design", "ui design", "ux/ui", "ui/ux", "product design"], "Prototyping": [],
    "Project Management": ["pmp", "project manager", "ניהול פרויקטים"], "Technical Writing": [],
    # Business, sales, marketing
    "Salesforce": ["sfdc"], "HubSpot": [], "CRM": [], "B2B Sales": ["b2b"], "Account Management": [],
    "Business Development": ["bizdev"], "Lead Generation": ["prospecting"], "Negotiation": [],
    "Customer Success": [], "Pre-Sales": ["presales", "solution engineering", "sales engineering"],
    "Digital Marketing": ["online marketing", "שיווק דיגיטלי"], "SEO": [], "SEM": ["ppc", "google ads"],
    "Content Marketing": ["copywriting", "content writing"], "Social Media": [], "Marketing Automation": ["marketo",
    "pardot"], "Product Marketing": [], "Growth Marketing": ["user acquisition", "performance marketing"],
    "Google Analytics": ["ga4"], "Brand Management": ["branding"], "Partnerships": ["channel partners"],
    "Go-to-Market": ["gtm", "go to market"],
    # Finance, legal, HR, operations
    "Excel": [], "Financial Modeling": ["financial models"], "Accounting": ["bookkeeping", "הנהלת חשבונות",
    "חשבונאות"], "CPA": ["רו\"ח", "רואה חשבון"], "FP&A": ["financial planning"], "IFRS": [], "US GAAP": ["gaap"],
    "SAP": [], "Priority ERP": ["priority"], "NetSuite": [], "ERP": [], "Payroll": ["שכר"], "Tax": ["taxation"],
    "Audit": ["auditing"], "Compliance": ["regulatory"], "Risk Management": [], "AML": ["kyc"], "Legal": ["law degree",
    "attorney", "עו\"ד", "עורך דין"], "Contracts": ["contract negotiation"], "Recruiting": ["talent acquisition",
    "sourcing", "גיוס"], "HR": ["human resources", "hrbp", "משאבי אנוש"], "Procurement": ["purchasing", "רכש"],
    "Supply Chain": ["logistics", "שרשרת אספקה", "לוגיסטיקה"], "Customer Support": ["customer service",
    "שירות לקוחות"], "Technical Support": ["tier 2", "tier 3", "תמיכה טכנית"],
    # Life sciences, medical
    "Clinical Trials": ["clinical research", "gcp guidelines"], "Regulatory Affairs": ["fda", "ce mark", "mdr"],
    "Quality Assurance (Regulated)": ["iso 13485", "gmp", "qms", "capa"], "Biology": ["molecular biology",
    "cell biology", "ביולוגיה"], "Chemistry": ["analytical chemistry", "כימיה"], "Bioinformatics": [],
    "Medical Devices": ["medical device"], "Lab Work": ["laboratory", "hplc", "pcr", "מעבדה"],
    # Languages people speak
    "English": ["fluent english", "אנגלית"], "Hebrew": ["עברית"], "Arabic": ["ערבית"], "Russian": ["רוסית"],
    "French": ["צרפתית"], "German": [], "Spanish": [],
}

# Spellings that are ordinary words in lower case: matched only exactly as written.
CASE_SENSITIVE = {"Go", "R", "C", "Excel", "Express", "Swift", "Rust", "Ruby", "Dart", "Oracle", "Git",
                  "Tax", "Audit", "Legal", "Operations", "Partnerships", "Statistics", "Agile", "Priority ERP",
                  "Electronics", "Embedded", "Lab Work", "SOC", "RF", "CAD", "RTL", "IAM", "AML", "ERP", "CRM",
                  "English", "Hebrew", "Arabic", "Russian", "French", "German", "Spanish", "Docker", "Compliance"}
# Spellings matched case-sensitively whatever their skill (short or common words).
EXACT_SPELLINGS = {"js", "ts", "cv", "ml", "gtm", "rails", "kernel", "analog", "lambda", "priority", "sourcing",
                   "logistics", "containers", "monitoring", "regulatory", "b2b", "roadmap", "ros", "laboratory",
                   "unix", "gitlab", "less"}
EXTRA_EXACT = {"R": ["R"], "C": ["C"]}   # languages written as one capital letter

# Some skills only make sense as "the job needs it", not as words in a company blurb.
LANGUAGE_SKILLS = {"English", "Hebrew", "Arabic", "Russian", "French", "German", "Spanish"}

_W = r"(?<![\w֐-׿+#.])"     # not glued to a word (Hebrew letters included)
_E = r"(?![\w֐-׿+#&])"


def _pattern(spelling: str) -> str:
    p = re.escape(spelling).replace(r"\ ", r"[\s-]+")
    return _W + p + (r"(?!\.\w)" if not spelling.endswith(".") else "") + _E


def _build() -> tuple[re.Pattern, re.Pattern, dict[str, str]]:
    loose, exact, owner = [], [], {}
    for name, extra in SKILLS.items():
        for sp in [name] + extra:
            key = sp.lower()
            owner.setdefault(key, name)
            owner.setdefault(sp, name)
            (exact if (name in CASE_SENSITIVE and sp == name) or key in EXACT_SPELLINGS else loose).append(sp)
    for name, spellings in EXTRA_EXACT.items():
        for sp in spellings:
            owner[sp] = name
            exact.append(sp)
    loose.sort(key=len, reverse=True)
    exact.sort(key=len, reverse=True)
    return (re.compile("|".join(_pattern(s) for s in loose), re.I),
            re.compile("|".join(_pattern(s) for s in exact)), owner)


_LOOSE, _EXACT, _OWNER = _build()
# "Go" / "R" / "C" count only next to other programming words, e.g. "Python, Go or Java".
_LANG_CONTEXT = re.compile(r"(python|java|c\+\+|rust|scala|programming|languages?|kotlin|go lang|ruby)", re.I)


def find_skills(text: str, limit: int = 8) -> list[str]:
    """Skills named in a job description, most relevant first, at most `limit`.

    Skills in the requirements part of the description come first; within each part,
    skills keep the order in which they first appear."""
    if not text:
        return []
    found: dict[str, tuple[int, int]] = {}   # skill -> (part, position)
    req_at = _requirements_start(text)
    for rx in (_LOOSE, _EXACT):
        for m in rx.finditer(text):
            sp = m.group(0)
            name = _OWNER.get(sp) or _OWNER.get(sp.lower()) or _OWNER.get(re.sub(r"[\s-]+", " ", sp.lower()))
            if not name:
                continue
            if sp in ("Go", "R", "C") and not _LANG_CONTEXT.search(text[max(0, m.start() - 60): m.end() + 60]):
                continue
            part = 0 if req_at is not None and m.start() >= req_at else 1
            pos = (part, m.start())
            if name not in found or pos < found[name]:
                found[name] = pos
    names = sorted(found, key=lambda n: found[n])
    # Prefer what the requirements ask for; the rest of the text (often the company's
    # own blurb, e.g. "a leading cybersecurity company") only fills in when the
    # requirements name few skills.
    required = [n for n in names if found[n][0] == 0]
    if len(required) >= 3:
        names = required + [n for n in names if found[n][0] == 1 and n in LANGUAGE_SKILLS]
    # Spoken languages are usually a footnote: list them after the professional skills.
    names = [n for n in names if n not in LANGUAGE_SKILLS] + [n for n in names if n in LANGUAGE_SKILLS]
    return names[:limit]


_REQ_RE = re.compile(
    r"(requirements|qualifications|what you(?:'|’)ll need|what we(?:'|’)re looking for|who you are|"
    r"what you bring|you have|must have|skills|דרישות(?: התפקיד)?|כישורים|ניסיון נדרש)",
    re.I,
)


def _requirements_start(text: str) -> int | None:
    m = _REQ_RE.search(text)
    return m.start() if m else None
