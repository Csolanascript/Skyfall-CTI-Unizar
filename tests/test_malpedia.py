import requests
from bs4 import BeautifulSoup
import json
import uuid
from datetime import datetime

def get_stix_bundle():
    url = "https://malpedia.caad.fkie.fraunhofer.de/families"
    headers = {"User-Agent": "Mozilla/5.0"}
    response = requests.get(url, headers=headers)
    soup = BeautifulSoup(response.text, 'html.parser')
    
    stix_objects = []
    # Seleccionamos las primeras 5 familias para la prueba por pantalla
    table_rows = soup.find_all('tr', class_='clickable-row')[:5]

    for row in table_rows:
        # Extracción de metadatos del HTML
        common_name = row.find('td', class_='common_name').text.strip()
        malpedia_id = row.find('td', class_='name').text.strip()
        os_tag = row.find('td', class_='os').find('i')['title'] if row.find('td', class_='os').find('i') else "Unknown"
        
        # Procesar strings de listas ['Actor1', 'Actor2']
        actors = eval(row.find('td', class_='actors').text.strip() or "[]")
        aliases = eval(row.find('td', class_='alt_names').text.strip() or "[]")

        # --- Transformación a Objeto STIX: MALWARE ---
        malware_id = f"malware--{uuid.uuid4()}"
        malware_stix = {
            "type": "malware",
            "spec_version": "2.1",
            "id": malware_id,
            "name": common_name,
            "is_family": True,
            "aliases": aliases,
            "external_references": [
                {"source_name": "malpedia", "external_id": malpedia_id}
            ],
            "labels": [os_tag.lower()],
            "created": datetime.now().isoformat() + "Z"
        }
        stix_objects.append(malware_stix)

        # --- Transformación a Objeto STIX: THREAT ACTOR ---
        for actor in actors:
            actor_id = f"threat-actor--{uuid.uuid4()}"
            actor_stix = {
                "type": "threat-actor",
                "spec_version": "2.1",
                "id": actor_id,
                "name": actor,
                "created": datetime.now().isoformat() + "Z"
            }
            stix_objects.append(actor_stix)

            # --- Relación STIX: Relationship (Actor USES Malware) ---
            rel_stix = {
                "type": "relationship",
                "spec_version": "2.1",
                "id": f"relationship--{uuid.uuid4()}",
                "relationship_type": "uses",
                "source_ref": actor_id,
                "target_ref": malware_id,
                "created": datetime.now().isoformat() + "Z"
            }
            stix_objects.append(rel_stix)

    # Creamos el Bundle final
    bundle = {
        "type": "bundle",
        "id": f"bundle--{uuid.uuid4()}",
        "objects": stix_objects
    }
    
    return bundle

# Ejecutar y mostrar por pantalla
if __name__ == "__main__":
    print("--- PRUEBA DE TRANSFORMACIÓN MALPEDIA A STIX 2.1 ---")
    resultado = get_stix_bundle()
    print(json.dumps(resultado, indent=4))