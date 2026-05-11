FROM python:3.10-slim

WORKDIR /app

# Copy requirements and install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt


RUN mkdir -p /root/.streamlit && \
    echo "[general]\ntelemetry.enabled = false" > /root/.streamlit/config.toml

#ENV STREAMLIT_BROWSER_GATHERUSAGESTATS=false


# Copy application code
COPY app.py .

# Copy assets folder into container
COPY assets /app/assets


# Expose Streamlit port
EXPOSE 8501


# Run Streamlit 

CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]

#RUN python --version && pip --version

#CMD ["python", "app.py"]


