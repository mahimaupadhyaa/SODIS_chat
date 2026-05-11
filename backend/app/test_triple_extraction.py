#!/usr/bin/env python3
"""
Test script to verify triple extraction is working correctly.
Run this from your backend directory:
  python test_triple_extraction.py
"""

import requests
import json

OLLAMA_URL = "http://localhost:11434"  # Adjust if needed

def test_extraction_simple():
    """Test with a simple, clear text"""
    
    test_text = """
    Apple Inc. was founded by Steve Jobs in 1976. The company is headquartered in Cupertino, California.
    Steve Jobs worked with Steve Wozniak to create the first Apple computer.
    """
    
    # Method 1: Using Llama 3.1 chat template
    prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>

You are a knowledge extraction assistant. Extract relationships from text and output them ONLY in this format:
ENTITY1 | RELATIONSHIP | ENTITY2

Do not include any explanations or additional text.<|eot_id|><|start_header_id|>user<|end_header_id|>

Extract relationships from this text:

{test_text}

<|eot_id|><|start_header_id|>assistant<|end_header_id|>

"""
    
    print("Testing triple extraction...")
    print("=" * 60)
    print(f"Input text: {test_text}")
    print("=" * 60)
    
    try:
        response = requests.post(
            f"{OLLAMA_URL}/api/generate",
            json={
                "model": "llama3.1:8b",
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.1,
                    "num_predict": 300,
                    "stop": ["<|eot_id|>"]
                }
            },
            timeout=60
        )
        
        if response.status_code == 200:
            result = response.json()
            output = result.get("response", "").strip()
            
            print("\nLLM Output:")
            print("-" * 60)
            print(output)
            print("-" * 60)
            
            # Parse triples
            triples = []
            for line in output.split("\n"):
                line = line.strip()
                if "|" in line:
                    parts = [p.strip() for p in line.split("|")]
                    if len(parts) == 3:
                        triples.append(parts)
            
            print(f"\n✅ Extracted {len(triples)} triples:")
            for head, rel, tail in triples:
                print(f"   {head} -[{rel}]-> {tail}")
            
            if len(triples) == 0:
                print("\n⚠️  No triples extracted! LLM might not be following format.")
                print("   Trying alternative prompt...")
                test_extraction_alternative()
                
        else:
            print(f"❌ Error: {response.status_code}")
            print(response.text)
            
    except Exception as e:
        print(f"❌ Exception: {e}")


def test_extraction_alternative():
    """Try a simpler, more direct prompt"""
    
    test_text = "Apple was founded by Steve Jobs. Microsoft was founded by Bill Gates."
    
    prompt = f"""Extract facts from this text. Output each fact as: SUBJECT | VERB | OBJECT

Text: {test_text}

Facts:"""
    
    print("\n\nTrying alternative prompt format...")
    print("=" * 60)
    
    try:
        response = requests.post(
            f"{OLLAMA_URL}/api/generate",
            json={
                "model": "llama3.1:8b",
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.0,
                    "num_predict": 200
                }
            },
            timeout=60
        )
        
        if response.status_code == 200:
            result = response.json()
            output = result.get("response", "").strip()
            
            print("Output:")
            print(output)
            print("=" * 60)
            
    except Exception as e:
        print(f"❌ Exception: {e}")


def test_rule_based():
    """Test rule-based extraction as fallback"""
    import re
    
    test_text = """
    Apple was founded by Steve Jobs in 1976.
    The company is based in Cupertino.
    Steve Jobs worked at Apple.
    """
    
    print("\n\nTesting rule-based extraction (fallback)...")
    print("=" * 60)
    
    patterns = [
        (r'(\w+(?:\s+\w+){0,2})\s+(?:was\s+)?founded\s+by\s+(\w+(?:\s+\w+){0,2})', 'founded_by'),
        (r'(\w+(?:\s+\w+){0,2})\s+(?:is\s+)?based\s+in\s+(\w+(?:\s+\w+){0,2})', 'based_in'),
        (r'(\w+(?:\s+\w+){0,2})\s+worked\s+at\s+(\w+(?:\s+\w+){0,2})', 'worked_at'),
    ]
    
    triples = []
    for pattern, rel_type in patterns:
        matches = re.findall(pattern, test_text, re.IGNORECASE)
        for match in matches:
            if len(match) == 2:
                triples.append((match[0].strip(), rel_type, match[1].strip()))
    
    print(f"✅ Rule-based extracted {len(triples)} triples:")
    for head, rel, tail in triples:
        print(f"   {head} -[{rel}]-> {tail}")


if __name__ == "__main__":
    print("🧪 Triple Extraction Test Suite")
    print("=" * 60)
    
    # Test 1: LLM extraction with chat template
    test_extraction_simple()
    
    # Test 2: Rule-based fallback
    test_rule_based()
    
    print("\n" + "=" * 60)
    print("✅ Testing complete!")
    print("\nIf LLM extraction returned 0 triples:")
    print("1. The prompt might need adjustment for your Llama version")
    print("2. Rule-based extraction will be used as fallback")
    print("3. Consider using spaCy or other NER tools for better results")