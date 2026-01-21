import streamlit as st
import pdfplumber
import json
import base64
import pandas as pd
from openai import OpenAI
from docx import Document
from io import BytesIO
from supabase import create_client, Client
from datetime import datetime

# --- 1. SETUP & CONFIG ---
st.set_page_config(page_title="AI Resume Strategist", layout="wide", page_icon="📝")

# Initialize Clients using Streamlit Secrets
try:
    client = OpenAI(api_key=st.secrets["OPENAI_API_KEY"])
    supabase: Client = create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])
except Exception as e:
    st.error("Credentials missing in Secrets. Please add OPENAI_API_KEY, SUPABASE_URL, and SUPABASE_KEY.")

# --- 2. HELPER FUNCTIONS ---

def extract_text_from_pdf(file):
    """Extracts text from uploaded PDF."""
    try:
        with pdfplumber.open(file) as pdf:
            return "".join([page.extract_text() for page in pdf.pages if page.extract_text()])
    except Exception as e:
        return f"Error reading PDF: {e}"

def create_docx(data):
    """Safely creates a Word document from JSON data."""
    doc = Document()
    
    # Safe Header Extraction
    contact = data.get('contact_info', {})
    if not isinstance(contact, dict): contact = {} # Fallback if AI flattens JSON
    
    name = contact.get('name', data.get('name', 'Your Name'))
    doc.add_heading(name, 0)
    
    # Define order of sections
    sections = ['summary', 'experience', 'skills', 'education']
    
    for section in sections:
        if section in data:
            doc.add_heading(section.replace("_", " ").capitalize(), level=1)
            content = data.get(section)
            
            if section == 'experience' and isinstance(content, list):
                for job in content:
                    p = doc.add_paragraph()
                    title = job.get('title', 'Position')
                    comp = job.get('company', 'Company')
                    p.add_run(f"{title} | {comp}").bold = True
                    for bullet in job.get('bullets', []):
                        doc.add_paragraph(bullet, style='List Bullet')
            
            elif isinstance(content, list):
                doc.add_paragraph(", ".join(map(str, content)))
            else:
                doc.add_paragraph(str(content))
    
    bio = BytesIO()
    doc.save(bio)
    return bio.getvalue()

# --- 3. UI TABS ---
tab1, tab2 = st.tabs(["🚀 Tailor Resume", "📜 History"])

with tab1:
    st.title("AI Resume Tailor & Gap Analyst")
    
    col1, col2 = st.columns(2)
    with col1:
        target_title = st.text_input("Target Job Title (e.g. Data Analyst)")
        target_company = st.text_input("Target Company (e.g. Google)")
        uploaded_file = st.file_uploader("Upload Current Resume (PDF)", type="pdf")
    
    with col2:
        job_desc = st.text_area("Paste Job Description Here", height=250)

    if st.button("Generate Tailored Resume"):
        if uploaded_file and job_desc:
            with st.spinner("AI is analyzing and rewriting..."):
                resume_text = extract_text_from_pdf(uploaded_file)
                
                # Strict JSON Prompt
                prompt = f"""
                Analyze this Resume and Job Description.
                1. Rewrite the Resume to match the JD. Use the STAR method for bullets.
                2. Identify 'skill_gaps' (list of missing skills).
                3. Provide a 'tip' for the interview.

                Structure the response ONLY as a JSON with these keys:
                {{
                    "contact_info": {{"name": "...", "details": "..."}},
                    "summary": "...",
                    "experience": [{{ "title": "...", "company": "...", "bullets": ["...", "..."] }}],
                    "skills": ["...", "..."],
                    "education": ["...", "..."],
                    "skill_gaps": ["...", "..."],
                    "tip": "..."
                }}

                RESUME: {resume_text}
                JD: {job_desc}
                """
                
                try:
                    response = client.chat.completions.create(
                        model="gpt-4o",
                        messages=[{"role": "system", "content": "You are a career coach. Return JSON only."},
                                  {"role": "user", "content": prompt}],
                        response_format={"type": "json_object"}
                    )
                    
                    full_result = json.loads(response.choices[0].message.content)
                    
                    # Display Skill Gaps
                    st.subheader("🎯 Skill Gap Analysis")
                    gaps = full_result.get('skill_gaps', [])
                    if gaps:
                        for gap in gaps:
                            st.warning(f"**Missing:** {gap}")
                    else:
                        st.success("No major skill gaps identified!")
                    
                    with st.expander("💡 Interview Strategy"):
                        st.write(full_result.get('tip', "Focus on your core strengths."))

                    # Create Word File
                    docx_bytes = create_docx(full_result)
                    
                    # Save to Cloud (Supabase)
                    b64_resume = base64.b64encode(docx_bytes).decode()
                    supabase.table("resumes").insert({
                        "job_title": target_title,
                        "company": target_company,
                        "resume_data": b64_resume
                    }).execute()
                    
                    st.success("Done! Your resume is ready and saved to history.")
                    st.download_button(
                        label="⬇️ Download Tailored Word Doc",
                        data=docx_bytes,
                        file_name=f"{target_company}_Tailored_Resume.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    )
                except Exception as e:
                    st.error(f"AI Error: {e}")
        else:
            st.warning("Please upload a file and paste a job description.")

with tab2:
    st.title("Application History")
    try:
        res = supabase.table("resumes").select("id, created_at, job_title, company").order("created_at", desc=True).execute()
        if res.data:
            df = pd.DataFrame(res.data)
            st.dataframe(df, use_container_width=True)
            
            selected_id = st.number_input("Enter ID to re-download", min_value=1, step=1)
            if st.button("Retrieve Resume"):
                row = supabase.table("resumes").select("resume_data, job_title").eq("id", selected_id).execute()
                if row.data:
                    binary_data = base64.b64decode(row.data[0]['resume_data'])
                    st.download_button("Download Now", binary_data, f"Past_Resume_{selected_id}.docx")
        else:
            st.info("No saved resumes found.")
    except Exception as e:
        st.error(f"Database Error: {e}")
