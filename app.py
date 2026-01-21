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
st.set_page_config(page_title="AI Resume Strategist", layout="wide")

# Initialize Clients (Using Secrets for Security)
try:
    client = OpenAI(api_key=st.secrets["OPENAI_API_KEY"])
    supabase: Client = create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])
except Exception as e:
    st.error("Missing Credentials. Please check your Streamlit Secrets.")

# --- 2. HELPER FUNCTIONS ---
def extract_text_from_pdf(file):
    with pdfplumber.open(file) as pdf:
        return "".join([page.extract_text() for page in pdf.pages])

def create_docx(data):
    doc = Document()
    doc.add_heading(data['contact_info'].get('name', 'Resume'), 0)
    
    for section in ['summary', 'experience', 'skills', 'education']:
        if section in data:
            doc.add_heading(section.replace("_", " ").capitalize(), level=1)
            if section == 'experience':
                for job in data['experience']:
                    p = doc.add_paragraph()
                    p.add_run(f"{job['title']} | {job['company']}").bold = True
                    for bullet in job.get('bullets', []):
                        doc.add_paragraph(bullet, style='List Bullet')
            elif isinstance(data[section], list):
                doc.add_paragraph(", ".join(data[section]))
            else:
                doc.add_paragraph(data[section])
    
    bio = BytesIO()
    doc.save(bio)
    return bio.getvalue()

# --- 3. UI TABS ---
tab1, tab2 = st.tabs(["🚀 Tailor Resume", "📜 Application History"])

with tab1:
    st.title("AI Resume Tailor & Gap Analyst")
    
    col1, col2 = st.columns(2)
    with col1:
        job_title = st.text_input("Target Job Title")
        company = st.text_input("Target Company")
        uploaded_file = st.file_uploader("Upload Current Resume (PDF)", type="pdf")
    
    with col2:
        job_desc = st.text_area("Paste Job Description Here", height=250)

    if st.button("Generate Tailored Resume"):
        if uploaded_file and job_desc:
            with st.spinner("Analyzing and Tailoring..."):
                resume_text = extract_text_from_pdf(uploaded_file)
                
                # AI Prompt
                prompt = f"""
                Compare this Resume and JD. 
                1. Tailor the resume into JSON.
                2. Identify 'skill_gaps' (list).
                3. Provide an 'interview_tip'.
                RESUME: {resume_text}
                JD: {job_desc}
                """
                
                response = client.chat.completions.create(
                    model="gpt-4o",
                    messages=[{"role": "system", "content": "You are a recruitment expert. Return JSON only."},
                              {"role": "user", "content": prompt}],
                    response_format={"type": "json_object"}
                )
                
                result = json.loads(response.choices[0].message.content)
                
                # Display Gaps
                st.subheader("🎯 Skill Gap Analysis")
                for gap in result.get('skill_gaps', []):
                    st.warning(f"**Gap Identified:** {gap}")
                
                # Generate & Save
                docx_bytes = create_docx(result.get('tailored_resume', result))
                
                # Save to Supabase
                b64_data = base64.b64encode(docx_bytes).decode()
                supabase.table("resumes").insert({
                    "job_title": job_title,
                    "company": company,
                    "resume_data": b64_data
                }).execute()
                
                st.success("Resume Optimized and Saved to Cloud!")
                st.download_button("Download Tailored Word Doc", docx_bytes, f"{company}_Resume.docx")

with tab2:
    st.title("Your Application History")
    res = supabase.table("resumes").select("id, created_at, job_title, company").execute()
    if res.data:
        history_df = pd.DataFrame(res.data)
        st.dataframe(history_df, use_container_width=True)
        
        selected_id = st.number_input("Enter ID to retrieve", min_value=1)
        if st.button("Download Selected"):
            row = supabase.table("resumes").select("resume_data, job_title").eq("id", selected_id).execute()
            if row.data:
                file_content = base64.b64decode(row.data[0]['resume_data'])
                st.download_button("Download Now", file_content, f"Retrieved_Resume.docx")
