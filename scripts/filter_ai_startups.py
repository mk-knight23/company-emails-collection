import json
import os
import re
from pathlib import Path

def filter_ai_startups():
    base_dir = Path(__file__).resolve().parent.parent
    validated_path = base_dir / "VALIDATED" / "validated_results.json"
    output_path = base_dir / "intelligence_pipeline" / "ai_startups_batch.json"
    
    if not validated_path.exists():
        print(f"Error: {validated_path} not found")
        return

    with open(validated_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # Prioritize AI/DeepTech
    priority_re = re.compile(r'\bai\b|\bintelligence\b|\bautonomous\b|\bneural\b|\bgenai\b|\bllm\b', re.IGNORECASE)
    # Broadened to high-growth tech signals
    broad_re = re.compile(r'tech|startup|innovation|labs|software|systems|data|digital|ventures|capital', re.IGNORECASE)
    
    filtered = {}
    
    # Pass 1: Strict AI
    for company, emails in data.items():
        if not emails: continue
        if priority_re.search(company) or any(email.lower().endswith(".ai") for email in emails):
            filtered[company] = emails
            if len(filtered) >= 150: break

    # Pass 2: High-Growth/Tech
    if len(filtered) < 150:
        for company, emails in data.items():
            if not emails or company in filtered: continue
            if broad_re.search(company):
                filtered[company] = emails
                if len(filtered) >= 150: break

    # Pass 3: Fill to 100 if still short (though 150 is the goal)
    if len(filtered) < 100:
        for company, emails in data.items():
            if not emails or company in filtered: continue
            filtered[company] = emails
            if len(filtered) >= 100: break

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(filtered, f, indent=2)
        
    print(f"Sucessfully filtered {len(filtered)} targeted companies to {output_path}")

if __name__ == "__main__":
    filter_ai_startups()
