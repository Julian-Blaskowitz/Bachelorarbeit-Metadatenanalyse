import os
from PIL import Image, ExifTags
from collections import Counter, defaultdict
from lxml import etree
import binascii
import re
import spacy
import traceback
import pandas as pd

nlp = spacy.load("de_core_news_md")

# Quelle: https://www.iptc.org/std/IIM/4.2/specification/IIMV4.2.pdf Seite 18FF
iptc_tag_mapping = {
    55: "Date Created",
    60: "Time Created",
    90: "Character Set",
    0:  "Record Version",
}

# Liste von Elementnamen die bei der XMP-Analyse geskipped werden sollen da sie nur eine strukturierende Funktion haben
strukturierte_tags = {"xmpmeta", "RDF", "Description", "Alt", "Seq", "Bag", "List", "li"}

email_regex = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")

# Quelle : https://github.com/mnestorov/regex-patterns?tab=readme-ov-file#germany
phone_regex = re.compile(r"^\+49[1-9][0-9]{1,14}$")

keywords = [
    "vertraulich", "geheim", "intern", "streng", "sensibel",
    "bank", "iban", "bic", "blz", "konto", "kreditkarte", "rechnung",
    "zahlung", "steuernummer", "gehalt",
    "abteilung", "team", "bereich", "leitung", "vorgesetzter",
    "standort", "dienststelle", "verwaltung", "organisation", "struktur",
    "vertrag", "protokoll", "bericht", "planung", "analyse", "strategie",
    "bewertung", "vereinbarung", "richtlinie", "formular",
    "prüfung", "test", "vortrag", "seminar", "klausur", "studienarbeit",
    "abschlussarbeit", "leistung", "note"
]

def finde_xmp_elemente(element, pfad):
    xmp_elemente = []

    # <dc:creator> -> Elementname ist creator
    elementname = etree.QName(element.tag).localname.strip()

    # Falls ein Elementname vorhanden ist wird dieser weiterverarbeitet
    if elementname != "":
        if elementname in strukturierte_tags:
            # Elementname ist in der Liste der Elemente die geskipped werden sollen

            # Keine Aktualisierung des Pfades
            aktueller_pfad = pfad
        elif pfad:
            # Es existiert bereits ein Pfad durch vorherigen Aufruf der Funktion

            # Pfad erweitern
            aktueller_pfad = pfad + "/" + elementname
        else:
            # Es existiert kein vorheriger Pfad

            # Der Elementname bildet den neuen Pfad
            aktueller_pfad = elementname

        if element.text and element.text.strip() != "" and len(element.text.strip()) <= 100:
            text_stripped = element.text.strip()

            attribut_liste = []
            if element.attrib:
                # Attribute vorhanden

                # Für jeden Attributeintrag wird eine Reihe in rows erstellt
                for attribut_name, attribut_wert in element.attrib.items():
                    if attribut_wert != "":

                        qname = etree.QName(attribut_name)
                        attribut_name_clean = qname.localname.strip()

                        attribut_liste.append({
                            "name": attribut_name_clean,
                            "wert": attribut_wert
                        })

            xmp_elemente.append({
                "pfad": aktueller_pfad,
                "wert": text_stripped,
                "attribute": attribut_liste
            })

        for child in element:
            xmp_elemente.extend(finde_xmp_elemente(child, aktueller_pfad))

    return xmp_elemente

# Extrahiert aus einem String den Teil der XMP-Metadaten
def extrahiere_xmp_block(text):

    # Text liegt als Byte vor wenn er aus den Pillow keys stammt
    text = text.decode("utf-8", errors="ignore")
    # Anfangs- und Endpunkt der XMP Metadaten bestimmmen
    xmp_start = text.find("<x:xmpmeta")
    xmp_end = text.find("</x:xmpmeta>")
    
    # return ohne Wert wenn kein Anfangs- oder Endpunkt bestimmt werden konnte
    if xmp_start == -1 or xmp_end == -1:
        return None

    # raw XMP mit Start- und Endpunkt festlegen
    xmp_block = text[xmp_start:xmp_end + len("</x:xmpmeta>")]

    return xmp_block

def bilde_xmp_block(hex_or_xml_string, raw):

    # Eventuell ist ein vorheriger Schritt nötig wenn man raw xmp hat wie in "Raw profile type xmp"
    # In diesem Fall wird der String vorher umgewandelt
    if raw:

        # Für den Typen "Raw profile type xmp" sind die ersten beiden Bytewerte für diese PNG-Dateien der WHS nicht Teil der XMP-Bytes 
        hex_or_xml_string = hex_or_xml_string.splitlines()[3:]
        # Bytes sind über mehrere Lines verteilt und müssen zusammengefügt werden
        hex_or_xml_string = "".join(hex_or_xml_string)
        # Entfernen von whitespace am Anfang und Ende
        hex_or_xml_string = hex_or_xml_string.lstrip()
        # Umwandlung in einen String
        hex_or_xml_string = binascii.unhexlify(hex_or_xml_string)
        hex_or_xml_string = hex_or_xml_string.decode("utf-8", errors="replace")

    try:
        xmpmeta_block = extrahiere_xmp_block(hex_or_xml_string)
    except ValueError as e:
        print(f"Fehler beim Finden des XMP-Metadatenblocks: {e}")
        return []

    informationen = []
    try:

        # Der Block mit den XMP-Metadaten wird in ein etree-Object umgewandelt zur weiteren Verarbeitung
        root = etree.fromstring(xmpmeta_block.encode("utf-8"))
        
        # Extract element text and attributes
        informationen = finde_xmp_elemente(root, path="")
        # informationen.extend(extract_attributes(root, path="rdf:Description"))
    except Exception as e:
        print(f"Fehler beim Erstellen der Baumstruktur des XMP-Metadatenblocks: {e}")

    return informationen

# Funktion zum aufsplitten der iptc Teile
# raw_input hat das folgende Format für beide raw profile iptc Inhalte:
# iptc
# 46                     (1c = Anfang der IPTC-Daten)          
# 3842494d04040000000000221c0237000a323032322d30352d33311c023c000e30373a31
# 303a30382d30373a3130 
def finde_iptc_teile(raw_iptc):

    zeilen = raw_iptc.strip().splitlines() 

    # Die ersten beiden Linien sind nutzlos (siehe Kommentar oben)
    inhalts_zeilen = zeilen[2:]

    # Hex String neuzusammenfügen ohne Seitenumbrüche
    hex_string = ""
    for zeile in inhalts_zeilen:
        stripped_line = zeile.strip()
        hex_string += stripped_line

    iptc_teile = []

    # Aktuelle Position des "1c" markers. Wird im nachfolgenden Loop schrittweise nach Hinten gesetzt
    aktuelle_position = hex_string.find("1c")

    # Hinzufügen der Parts aus dem IPTC String
    while True:
            
            # Nächsten Trenner suchen
            naechste_position = hex_string.find("1c", aktuelle_position + 2)
            if naechste_position == -1:
                # Kein weiterer "1c" Trenner mehr vorhanden -> letzter Part
                iptc_teile.append(hex_string[aktuelle_position:])
                break
            else:
                # Weitere "1c" Trenner vorhanden -> alles bis zum Trenner als Part hinzufügen
                iptc_teile.append(hex_string[aktuelle_position:naechste_position])
                # Aktuelle Position auf die nächste Position setzen
                aktuelle_position = naechste_position  # Aktuelle Position

    return iptc_teile

# Funktion zum extrahieren der Werte eines einzelnen iptc Teils
def parse_iptc_teil(iptc_teil):

    # "1c" ist immer am Anfang vorhanden und wird nur als Trenner verwendet
    iptc_teil = iptc_teil[2:]

    # IPTC Teile. Für eine genauere Erklärung siehe Bachelorarbeit
    record_nummer_hex = iptc_teil[0:2]
    dataset_nummer_hex = iptc_teil[2:4]
    daten_laenge_hex = iptc_teil[4:8]

    # Int Konvertierung aus Hexadezimalwert(16)
    daten_laenge = int(daten_laenge_hex, 16)
    record_nummer = int(record_nummer_hex, 16)
    dataset_nummer = int(dataset_nummer_hex, 16)


    data_hex = iptc_teil[8:8+daten_laenge*2]

    # Umwandung in Bytes und anschließend zu String
    data_bytes = bytes.fromhex(data_hex)
    data_inhalt = data_bytes.decode("latin1")

    return {
        "Record Number": record_nummer,
        "DataSet Number": dataset_nummer,
        "Data Length": daten_laenge,
        "Data": data_inhalt
    }

def print_top_felder_und_werte(name, feldnamen_counter, werte, felder_top_n, werte_top_n):

    print(f"Häufige Werte in Metadatenfeldern für {name} (Top {felder_top_n} Felder mit Top {werte_top_n} Werten):")

    # Sortierung in absteigender Reihenfolge der Werte
    top_felder = feldnamen_counter.most_common(felder_top_n)

    # Ausgabe der n Häufigsten Felder und der n Häufigsten Werte dieser Felder
    for schluessel, anzahl in top_felder:
        print(f"\nFeld: {schluessel} (insgesamt {anzahl} Vorkommen)")
        anzahl_werte = werte.get(schluessel)
        if anzahl_werte:
            for wert, anzahl in anzahl_werte.most_common(werte_top_n):
                print(f" - {wert}: {anzahl}x")

def print_top_xmp_felder_werte_attribute(feldnamen_counter, werte, felder_top_n, werte_top_n, attribute_top_n):
    print(f"\nHäufige Werte in Metadatenfeldern für XMP (Top {felder_top_n} Felder mit Top {werte_top_n} Werten und Top {attribute_top_n} Attributen):")

    # Sort fields by total count
    top_felder = feldnamen_counter.most_common(felder_top_n)

    for feld, gesamt_anzahl in top_felder:
        print(f"\nFeld: {feld} (insgesamt {gesamt_anzahl} Vorkommen)")

        werte = werte.get(feld)

        # Get top N values sorted by "zaehler"
        sorted_values = sorted(
            werte.items(),
            key=lambda item: item[1]["zaehler"],
            reverse=True
        )[:werte_top_n]

        for wert, vorkommen_und_attribute in sorted_values:
            zaehler = vorkommen_und_attribute.get("zaehler")
            print(f" Wert: {wert} (insgesamt {zaehler} Vorkommen)")

            attribut_counter = vorkommen_und_attribute.get("attribute")
            if not attribut_counter or not isinstance(attribut_counter, Counter):
                print("  Keine Attribut-Informationen gefunden.")
                continue

            for attribut_key, attribut_anzahl in attribut_counter.most_common(attribute_top_n):
                print(f"   - {attribut_key}: {attribut_anzahl}x")

def zähle_metadaten_vorkommen(pfad):

    metadaten_statistiken = {
        "img_info_keys": Counter(),       # Die Anzahl der Exif und XMP Felder sind in diesen Werten enthalten
        "iptc_file_count": 0,             # Die Anzahl der IPTC Felder muss seperat ermittelt werden
        "exif_keys": Counter(),
        "xmp_keys": Counter(),
        "iptc_keys": Counter(),

        "img_info_values": defaultdict(Counter),
        "exif_values": defaultdict(Counter),
        "xmp_values": defaultdict(dict),
        "iptc_values": defaultdict(Counter),

        "xmp_CreatorTool_cooccurrence_keys" : Counter(),
        "pdf_author_counter" : Counter()
    }


    for dateiname in os.listdir(pfad):
        vollstaendiger_pfad = os.path.join(pfad, dateiname)

        try:
            with Image.open(vollstaendiger_pfad) as png_datei:

                if hasattr(png_datei, "text"):
                    combined = {**png_datei.info, **png_datei.text}
                else:
                    combined = png_datei.info

                for key, value in combined.items():
                    metadaten_statistiken["img_info_keys"][key] += 1
                    if key not in ["Raw profile type exif", "Raw profile type xmp", "XML:com.adobe.xmp", "xmp" ,"xmp:CreatorTool" ,"Raw profile type iptc"]:
                        try:
                            metadaten_statistiken["img_info_values"][key][value] += 1
                        except:
                            pass
                    elif key == "Raw profile type exif":
                        exif = png_datei.getexif()
                        for tag_id, value in exif.items():
                            tag = ExifTags.TAGS.get(tag_id)
                            metadaten_statistiken["exif_keys"][tag] += 1
                            metadaten_statistiken["exif_values"][tag][value] += 1
                         
                    elif key == "Raw profile type xmp":
                        xmp_block= bilde_xmp_block(value, raw=True)
                        if xmp_block:
                            dataframe_xmp = pd.DataFrame(xmp_block)

                            # Sammeln der XMP Keys
                            path_counts = dataframe_xmp["pfad"].value_counts()

                            for path, count in path_counts.items():
                                metadaten_statistiken["xmp_keys"][path] += count

                            # Für die XMP Werte werden zusätzlich zum Feldwert noch die Attribute erfasst
                            for index, row in dataframe_xmp.iterrows():
                                path = row["pfad"]
                                value = row["wert"]
                                attributes = row["attribute"]  # List of dicts

                                # Initialize nested dicts if needed
                                if path not in metadaten_statistiken["xmp_values"]:
                                    metadaten_statistiken["xmp_values"][path] = {}

                                if value not in metadaten_statistiken["xmp_values"][path]:
                                    metadaten_statistiken["xmp_values"][path][value] = {
                                                                                    "zaehler": 1,            
                                                                                    "attribute": Counter()
                                                                                }
                                else:
                                    metadaten_statistiken["xmp_values"][path][value]["zaehler"] += 1

                                # Count each attribute by name
                                for attribut in attributes:
                                    attribut_name = attribut.get("name")
                                    metadaten_statistiken["xmp_values"][path][value]["attribute"][attribut_name] += 1


                    elif key == "XML:com.adobe.xmp":
                        xmp_block = bilde_xmp_block(value, raw=False)
                        if xmp_block:
                            dataframe_xmp = pd.DataFrame(xmp_block)

                            # Sammeln der XMP Keys
                            path_counts = dataframe_xmp["pfad"].value_counts()

                            for path, count in path_counts.items():
                                metadaten_statistiken["xmp_keys"][path] += count

                            # Für die XMP Werte werden zusätzlich zum Feldwert noch die Attribute erfasst
                            for index, row in dataframe_xmp.iterrows():
                                path = row["pfad"]
                                value = row["wert"]
                                attributes = row["attribute"]  # List of dicts

                                # Initialize nested dicts if needed
                                if path not in metadaten_statistiken["xmp_values"]:
                                    metadaten_statistiken["xmp_values"][path] = {}

                                if value not in metadaten_statistiken["xmp_values"][path]:
                                    metadaten_statistiken["xmp_values"][path][value] = {
                                                                                    "zaehler": 1,            
                                                                                    "attribute": Counter()
                                                                                }
                                else:
                                    metadaten_statistiken["xmp_values"][path][value]["zaehler"] += 1

                                # Count each attribute by name
                                for attribut in attributes:
                                    attribut_name = attribut.get("name")
                                    metadaten_statistiken["xmp_values"][path][value]["attribute"][attribut_name] += 1

                         
                    elif key == "Raw profile type iptc":
                        iptc_teile = finde_iptc_teile(value)
                        
                        parsed_iptc_teile = []
                        for part in iptc_teile:
                            parsed_iptc_tail = parse_iptc_teil(part)
                            if parsed_iptc_tail is not None:
                                parsed_iptc_teile.append(parsed_iptc_tail)
                        
                        for item in parsed_iptc_teile:
                            dataset_number = item["DataSet Number"]
                            tag_name = iptc_tag_mapping.get(dataset_number)
                            value = item.get("Data (raw ASCII filtered)")    
                            metadaten_statistiken["iptc_keys"][tag_name] += 1
                            metadaten_statistiken["iptc_values"][tag_name][value] += 1
                           
                         
                    elif key == "xmp:CreatorTool":
                        # Speichern welche Felder zusammen mit xmp:CreatorTool auftauchen
                        for key in png_datei.text:
                            metadaten_statistiken["xmp_CreatorTool_cooccurrence_keys"][key] += 1

                        # Speichern welche Arten von pdf:Author zusammen mit xmp:CreatorTool auftauchen
                        pdf_author = png_datei.text.get("pdf:Author", "")
                        metadaten_statistiken["pdf_author_counter"][pdf_author] += 1
                     
        except Exception as e:
            print(f"Fehler bei Datei "{filename}": {e}")
            traceback.print_exc()

    print("\n")
    print("Anzahl der Metadatenfelder für alle Dateien insgesamt (absteigend sortiert):")
    for key, count in metadaten_statistiken["img_info_keys"].most_common():
        print(f" - {key}: {count} Dateien")

    print_top_felder_und_werte(name="img_info", keys_counter=metadaten_statistiken["img_info_keys"], values_dict=metadaten_statistiken["img_info_values"], 
                            field_top_n=10, value_top_n=3)
    print_top_felder_und_werte(name="exif", keys_counter=metadaten_statistiken["exif_keys"], values_dict=metadaten_statistiken["exif_values"], field_top_n=20, value_top_n=0)
    print_top_felder_und_werte(name="iptc", keys_counter=metadaten_statistiken["iptc_keys"], values_dict=metadaten_statistiken["iptc_values"], field_top_n=10, value_top_n=3)
    print_top_xmp_felder_werte_attribute(keys_counter=metadaten_statistiken["xmp_keys"], values_dict=metadaten_statistiken["xmp_values"], 
                                           field_top_n=20, value_top_n=3, attr_top_n=0)

def kombiniere_metadaten(pfad):

    ausgewaehlte_metadaten = {}

    for dateiname in os.listdir(pfad):

        ausgewaehlte_metadaten[dateiname] = {
            "Autor": set(),
            "Software": set(),
            "Kamerainformationen": set(),
        }

        vollstaendiger_pfad = os.path.join(pfad, dateiname)
        try:

            with Image.open(vollstaendiger_pfad) as img:

                if hasattr(img, "text"):
                    combined = {**img.info, **img.text}
                else:
                    combined = img.info

                for key, wert in combined.items():
                    if key == "comment" or key == "Comment":
                        if wert == "Image generated by GPL Ghostscript (device=ppmraw)" or key == "Created with GIMP":
                            ausgewaehlte_metadaten[dateiname]["Software"].add(wert)
                        else:
                            continue
                    elif key == "pdf:Author":
                        ausgewaehlte_metadaten[dateiname]["Autor"].add(wert)
                    elif key == "Software":
                        ausgewaehlte_metadaten[dateiname]["Software"].add(wert)
                    elif key == "Raw profile type xmp":
                        xmp_lines = bilde_xmp_block(wert, raw=True)
                        df = pd.DataFrame(xmp_lines)

                        # Für die XMP Werte werden zusätzlich zum Feldwert noch die Attribute erfasst
                        for index, row in df.iterrows():
                            pfad = row["pfad"]
                            wert = row["wert"]

                            if pfad == "Autor":
                                ausgewaehlte_metadaten[dateiname]["Autor"].add(wert)
                            elif pfad == "CreatorTool":
                                ausgewaehlte_metadaten[dateiname]["Software"].add(wert)
                            elif pfad == "xmpCreatorTool":
                                ausgewaehlte_metadaten[dateiname]["Software"].add(wert)
                    elif key == "XML:com.adobe.xmp":
                        xmp_lines = bilde_xmp_block(wert, raw=False)
                        df = pd.DataFrame(xmp_lines)

                        # Für die XMP Werte werden zusätzlich zum Feldwert noch die Attribute erfasst
                        for index, row in df.iterrows():
                            pfad = row["pfad"]
                            wert = row["wert"]

                            if pfad == "Autor":
                                ausgewaehlte_metadaten[dateiname]["Autor"].add(wert)
                            elif pfad == "CreatorTool":
                                ausgewaehlte_metadaten[dateiname]["Software"].add(wert)
                            elif pfad == "xmpCreatorTool":
                                ausgewaehlte_metadaten[dateiname]["Software"].add(wert)
                    elif key == "Raw profile type exif":
                        exif = img.getexif()
                        Model = ""
                        Make = ""
                        for tag_id, wert in exif.items():
                            tag_name = ExifTags.TAGS.get(tag_id, tag_id)
                            if tag_name == "Artist":
                                ausgewaehlte_metadaten[dateiname]["Autor"].add(str(wert))
                            if tag_name == "Software":
                                ausgewaehlte_metadaten[dateiname]["Software"].add(str(wert))
                            if tag_name == "Model":
                                Model = str(wert)
                            if tag_name == "Make":
                                Model = str(wert)
                        if Model != "" and Make != "":
                            ausgewaehlte_metadaten[dateiname]["Software"].add(Make + " " + Model)
                    elif key == "xmp:CreatorTool":
                        ausgewaehlte_metadaten[dateiname]["Software"].add(wert)

        except Exception as e:
            print(f"Fehler bei Datei "{filename}": {e}")
            traceback.print_exc()

    # Hier wird gezählt, wie oft jedes Feld befüllt ist
    Vorkommensanzahl_Metadaten = Counter()

    for daten in ausgewaehlte_metadaten.values():
        for feld, inhalt in daten.items():
            if inhalt:
                Vorkommensanzahl_Metadaten[feld] += len(inhalt)

    # Sortierte Ausgabe
    print("Felder nach Häufigkeit der Befüllung (absteigend sortiert):\n")
    for feld, anzahl in Vorkommensanzahl_Metadaten.most_common():
        print(f"{feld}: {anzahl} Dateien")

    kombi_autor_software = 0
    kombi_autor_kamera = 0 
    
    print("\nVorhandene Kombinationen:")
    for data in ausgewaehlte_metadaten.values():
        if data["Autor"] and data["Software"]:
            kombi_autor_software += (len(data["Autor"]) * len(data["Software"]))
        if data["Autor"] and data["Kamerainformationen"]:
            kombi_autor_kamera += (len(data["Autor"]) * len(data["Kamerainformationen"]))

    # Ausgabe
    print(f"Kombinationen von Autor und Software: {kombi_autor_software}")
    print(f"Kombinationen von Autor und Kameraeinstellungen: {kombi_autor_kamera}")


if __name__ == "__main__":
    folder_path = r"C:\Users\Julian\Desktop\Bachelorarbeit\WHS_Statistiken\downloads\png"
    zähle_metadaten_vorkommen(folder_path)
    kombiniere_metadaten(folder_path)
