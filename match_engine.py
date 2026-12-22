import os
import json
import re

# Auto-load .env file if present
def _load_env():
    env_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(env_file):
        with open(env_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if k:
                        os.environ[k] = v

_load_env()

# Safe import for pypdf
try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

# Safe import for google genai
try:
    from google import genai
except ImportError:
    genai = None


def extract_text_from_pdf(file_stream):
    """
    Extracts plain text from an uploaded PDF file stream completely in-memory.
    Returns string of extracted text. Never touches the disk.
    """
    if PdfReader is None:
        print("Warning: pypdf is not installed. Run 'pip install pypdf'.")
        return ""

    try:
        import io
        if hasattr(file_stream, "read"):
            content = file_stream.read()
            if hasattr(file_stream, "seek"):
                try:
                    file_stream.seek(0)
                except Exception:
                    pass
            stream_obj = io.BytesIO(content)
        else:
            stream_obj = file_stream

        reader = PdfReader(stream_obj)
        text = ""
        for page in reader.pages:
            extracted = page.extract_text()
            if extracted:
                text += extracted + "\n"
        return text.strip()
    except Exception as e:
        print(f"Error reading PDF in memory: {e}")
        return ""


def _dynamic_keyword_match(resume_text, job_description):
    """
    Completely dynamic fallback analyzer that extracts domain-agnostic keywords
    directly from the provided job description and matches them against the resume text.
    Contains ZERO hardcoded technical stacks or values.
    Works for Frontend, Backend, DevOps, Data, Mobile, or any other field.
    """
    STOPWORDS = {
        'a', 'about', 'above', 'across', 'after', 'again', 'against', 'all', 'almost', 'also',
        'am', 'an', 'and', 'any', 'are', 'aren', 'arent', 'as', 'at', 'be', 'because', 'been',
        'before', 'being', 'below', 'between', 'both', 'but', 'by', 'can', 'candidate', 'candidates',
        'could', 'd', 'degree', 'did', 'didn', 'do', 'does', 'doesn', 'doing', 'don', 'dont',
        'down', 'during', 'each', 'etc', 'experience', 'experienced', 'few', 'for', 'from',
        'further', 'good', 'great', 'had', 'hadn', 'has', 'hasn', 'have', 'haven', 'having',
        'he', 'her', 'here', 'hers', 'herself', 'him', 'himself', 'his', 'how', 'i', 'if',
        'in', 'into', 'is', 'isn', 'it', 'its', 'itself', 'job', 'just', 'knowledge', 'll',
        'looking', 'm', 'ma', 'me', 'might', 'more', 'most', 'must', 'my', 'myself', 'need',
        'needed', 'needs', 'no', 'nor', 'not', 'now', 'o', 'of', 'off', 'on', 'once', 'only',
        'or', 'other', 'our', 'ours', 'ourselves', 'out', 'over', 'own', 'per', 'plus',
        'position', 'preferred', 'qualifications', 'qualified', 're', 'require', 'required',
        'requirement', 'requirements', 'responsibilities', 'responsibility', 'role', 'roles',
        's', 'same', 'seeking', 'should', 'skill', 'skills', 'so', 'some', 'strong', 'such',
        't', 'team', 'than', 'that', 'the', 'their', 'theirs', 'them', 'themselves', 'then',
        'there', 'these', 'they', 'this', 'those', 'through', 'to', 'too', 'under', 'until',
        'up', 've', 'very', 'was', 'wasn', 'we', 'well', 'were', 'weren', 'what', 'when',
        'where', 'which', 'while', 'who', 'whom', 'why', 'will', 'with', 'within', 'without',
        'won', 'work', 'working', 'works', 'would', 'y', 'year', 'years', 'you', 'your', 'yours',
        'developer', 'developers', 'engineer', 'engineers', 'specialist', 'specialists',
        'lead', 'senior', 'junior', 'mid', 'intern', 'analyst', 'manager', 'director', 'architect'
    }

    # Extract dynamic terms/keywords from the job description
    tokens = re.findall(r'[a-zA-Z0-9+#./]{2,}', job_description)
    seen = set()
    jd_terms = []
    for token in tokens:
        clean = token.strip('.,/()[]:;').strip()
        lower = clean.lower()
        if (
            len(clean) >= 2
            and lower not in STOPWORDS
            and lower not in seen
            and not clean.isdigit()
        ):
            seen.add(lower)
            jd_terms.append(clean)

    resume_lower = resume_text.lower()
    matched = []
    missing = []

    for term in jd_terms:
        # Match as whole word or boundary token
        pattern = r'(?:\b|_)' + re.escape(term.lower()) + r'(?:\b|_)'
        if re.search(pattern, resume_lower):
            matched.append(term)
        else:
            missing.append(term)

    total = len(matched) + len(missing)
    if total > 0:
        score = int((len(matched) / total) * 100)
    else:
        score = 65

    score = max(min(score, 95), 35)
    top_matched = matched[:8]
    top_missing = missing[:6]

    missing_str = ", ".join(top_missing) if top_missing else "none noted"
    return {
        "match_score": score,
        "role_identified": "Role from Job Description",
        "matched_skills": top_matched,
        "missing_skills": top_missing,
        "hr_verdict": f"Candidate demonstrates approximately {score}% alignment with key competencies identified in the job description.",
        "suggestions": f"Consider highlighting specific project achievements with: {missing_str}." if top_missing else "Resume aligns well with the stated job requirements."
    }


def analyze_resume_match(resume_text, job_description):
    """
    Performs a professional HR & Technical Recruiter candidate review using Google Gemini AI.
    100% dynamic - works across ANY discipline (Frontend, Backend, DevOps, Fullstack, Mobile, Data, etc.)
    with ZERO hardcoded skills or domain bias.
    """
    resume_clean = (resume_text or "").strip()
    jd_clean = (job_description or "").strip()

    if not resume_clean or not jd_clean:
        return {
            "match_score": 0,
            "role_identified": "Unspecified",
            "matched_skills": [],
            "missing_skills": [],
            "hr_verdict": "Insufficient information: Both resume content and job description are required for an HR evaluation.",
            "suggestions": "Please provide complete resume text and a detailed job description."
        }

    _load_env()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    # If API key is not configured or genai library is unavailable, use dynamic NLP fallback
    if not api_key or api_key == "your_gemini_api_key_here" or genai is None:
        return _dynamic_keyword_match(resume_clean, jd_clean)

    prompt = f"""You are an elite Senior Technical Recruiter and Talent Acquisition Director with over 15 years of hiring experience across all engineering domains (Frontend, Backend, Fullstack, DevOps, Cloud/SRE, Mobile, Data Engineering, AI/ML, QA, Security, etc.).

Your objective is to conduct an objective, thorough, and professional resume match review comparing the Candidate's Resume against the Job Description (JD).

CRITICAL EVALUATION RULES:
1. ZERO HARDCODED BIAS: Adapt 100% dynamically to whatever role, seniority level, and tech stack is in the Job Description and Resume. Never assume or favor any specific technology.
2. ATS & HR ALIGNMENT SCORE (0-100%):
   - 90-100%: Exceptional match. Possesses almost all core and preferred qualifications, direct relevant experience, and stack match.
   - 75-89%: Strong candidate. Possesses core required skills with minor secondary gaps that can be easily learned on the job.
   - 50-74%: Partial match. Has transferable fundamentals or some overlapping skills, but notable gaps in critical stack or seniority.
   - Below 50%: Weak / Misaligned match. Major tech stack divergence, domain mismatch, or lacks essential core requirements.
3. DOMAIN & ROLE IDENTIFICATION: Dynamically identify the target job title and domain (e.g. "Senior DevOps / Cloud Engineer", "Frontend Developer", "Backend Software Engineer", etc.).
4. MATCHED SKILLS: Dynamically list the specific technical skills, tools, frameworks, concepts, or qualifications that are mentioned in the JD AND verified in the resume.
5. MISSING SKILLS / GAPS: Dynamically list the important requirements, tools, frameworks, architectural concepts, or qualifications mentioned in the JD that are MISSING or weakly mentioned in the resume.
6. HR VERDICT: Provide a 2-3 sentence professional executive HR recruiter evaluation summarizing candidate fit, strengths, and interview viability.
7. ACTIONABLE SUGGESTIONS: Provide 1-2 high-impact, actionable recommendations for the candidate to bridge gaps or optimize their profile for this specific role.

CANDIDATE RESUME:
{resume_clean}

JOB DESCRIPTION:
{jd_clean}

Return ONLY a valid JSON object without markdown formatting, code fences, or additional text:
{{
  "match_score": <integer percentage between 0 and 100>,
  "role_identified": "<detected role title>",
  "matched_skills": ["<skill1>", "<skill2>"],
  "missing_skills": ["<missing skill1>", "<missing skill2>"],
  "hr_verdict": "<2-3 sentence executive HR assessment>",
  "suggestions": "<actionable recruiter suggestions to bridge gaps>"
}}"""

    # Failover across available fast models
    models_to_try = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"]
    last_err = None

    try:
        client = genai.Client(api_key=api_key)

        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config={"response_mime_type": "application/json"}
                )
                if response and response.text:
                    response_text = response.text.strip()

                    # Strip code block wrappers if any
                    if response_text.startswith("```"):
                        response_text = re.sub(r"^```[a-zA-Z]*\n?", "", response_text)
                        response_text = re.sub(r"\n?```$", "", response_text)

                    # Extract JSON object substring
                    json_match = re.search(r"\{[\s\S]*\}", response_text)
                    if json_match:
                        response_text = json_match.group(0)

                    result = json.loads(response_text)

                    # Validate and sanitize fields
                    score = int(result.get("match_score", 65))
                    score = max(0, min(100, score))
                    role_id = str(result.get("role_identified", "Target Role"))
                    matched = list(result.get("matched_skills", []))
                    missing = list(result.get("missing_skills", []))
                    hr_verdict = str(result.get("hr_verdict", "Candidate profile evaluated against job criteria."))
                    suggestions = str(result.get("suggestions", "Align your resume with missing skills from the job description."))

                    return {
                        "match_score": score,
                        "role_identified": role_id,
                        "matched_skills": matched,
                        "missing_skills": missing,
                        "hr_verdict": hr_verdict,
                        "suggestions": suggestions
                    }
            except Exception as err:
                last_err = err
                continue

        # If all Gemini models failed or timed out, fall back to dynamic keyword analysis
        print(f"Gemini API warning, fallback used: {last_err}")
        return _dynamic_keyword_match(resume_clean, jd_clean)

    except Exception as e:
        print(f"Gemini Client error, fallback used: {e}")
        return _dynamic_keyword_match(resume_clean, jd_clean)

