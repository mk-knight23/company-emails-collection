import json
import csv
import re
from pathlib import Path

def filter_services_batch():
    base_dir = Path(__file__).resolve().parent.parent
    validated_json_path = base_dir / "VALIDATED" / "validated_results.json"
    validated_csv_path = base_dir / "VALIDATED" / "validated_emails.csv"
    output_path = base_dir / "intelligence_pipeline" / "services_batch.json"
    
    filtered = {}

    # Helper to check if a name is a real company or junk
    def is_real_company(name):
        # Junk text fragments are usually long or contain PDF-like markers
        if len(name.split()) > 5: return False
        if re.search(r'\d{3}-|\d{2}/|\.xlsx|Chapter|Figure|Data|Analysis|LSEG|Section|Table', name): return False
        return True

    services_re = re.compile(r'service', re.IGNORECASE)

    # 1. Load from JSON
    if validated_json_path.exists():
        with open(validated_json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            for company, emails in data.items():
                if emails and services_re.search(company) and is_real_company(company):
                    filtered[company] = emails
                    if len(filtered) >= 60: break

    # 2. Load from CSV if still short
    if len(filtered) < 60 and validated_csv_path.exists():
        with open(validated_csv_path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader, None) # Skip header
            for row in reader:
                if len(row) < 2: continue
                company, emails_str = row[0], row[1]
                if company not in filtered and services_re.search(company) and is_real_company(company):
                    emails = [e.strip() for e in emails_str.split(',') if e.strip()]
                    if emails:
                        filtered[company] = emails
                        if len(filtered) >= 60: break

    # 3. If STILL short, look for "Consulting", "Solutions", "Managed"
    if len(filtered) < 60:
        broad_re = re.compile(r'consulting|solutions|managed|group|partners', re.IGNORECASE)
        # Search JSON again for broad tech firms
        if validated_json_path.exists():
            with open(validated_json_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                for company, emails in data.items():
                    if company not in filtered and emails and broad_re.search(company) and is_real_company(company):
                        filtered[company] = emails
                        if len(filtered) >= 60: break

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(filtered, f, indent=2)
        
    print(f"Sucessfully filtered {len(filtered)} targeted 'Service/Tech' companies to {output_path}")

if __name__ == "__main__":
    filter_services_batch()
