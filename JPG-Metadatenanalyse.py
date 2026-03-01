import os
import re
import xml.etree.ElementTree as ET
from PIL import Image, ExifTags
from iptcinfo3 import IPTCInfo
from lxml import etree
from collections import Counter, defaultdict
import traceback
import spacy
import pandas as pd

nlp = spacy.load("de_core_news_md")

email_regex = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")

# Quelle : https://github.com/mnestorov/regex-patterns?tab=readme-ov-file#germany
phone_regex = re.compile(r"^\+49[1-9][0-9]{1,14}$")

# Tags, die beim XML-Pfad ignoriert werden sollen
strukturierungs_tags = {"xmpmeta", "RDF", "Description", "Alt", "Seq", "Bag", "List", "li"}

# Mapping für IPTS-Tags zu ihren Namen
# Quelle: IPTC - NAA Information Interchange Model Version 4
# Die Tags mit den Nummern 28 und 117 konnten nicht zugeordnet werden
IPTC_tag_mapping = {
    5: "Object Name",
    25: "Keywords",
    28: "Nicht zuzuordnen",
    40: "Special Instructions",
    55: "Date Created",
    60: "Time Created",
    62: "Digital Creation Date",
    63: "Digital Creation Time",
    80: "By-line",
    85: "By-line Title",
    90: "City",
    95: "Province/State",
    101: "Country/Primary Location Name",
    105: "Headline",
    110: "Credit",
    115: "Source",
    116: "Copyright Notice",
    117: "Nicht zuzuordnen",
    120: "Caption/Abstract",
    122: "Writer/Editor",
}

# Eine Liste verschiedener Keywords die Hinweise auf sensible Inhalte geben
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

def finde_namen_emails_telefonnummern(text):
    ergebnisse = {
        "namen": set(),
        "emails": set(),
        "telefon_nummern": set()
    }

    ergebnisse["emails"].update(email_regex.findall(text))
    ergebnisse["telefon_nummern"].update(phone_regex.findall(text))
    
    # Namenssuche mit künstlicher Intelligenz
    doc = nlp(text)
    for ent in doc.ents:
        if ent.label_ in ("PER", "PERSON"):
            ergebnisse["namen"].add(ent.text)
    return ergebnisse

# Funktion zur Extrahierung von Exif-Daten
def extrahiere_exif_felder(jpg_datei):
    # Speichert die Exif Felder und Inhalte zur angegeben Datei
    exif_felder = {}
    try:
        # Exif Daten des offiziellen Standards speichern
        exif_daten = jpg_datei.getexif()

        if exif_daten:
            for tag_id, wert in exif_daten.items():
                tag_name = ExifTags.TAGS.get(tag_id, tag_id)

                if isinstance(wert, bytes):
                    # Falls Bytewert vorhanden dann wird dieser versucht zu übersetzen

                    wert = wert.decode("utf-8", errors="replace")

                wert = str(wert)
                # entweder passenden Wert für tag finden oder die tag_id so verwenden wenn kein Wert gefunden wird
                tag_name = ExifTags.TAGS.get(tag_id, tag_id)
                if wert.strip() != "":
                # Nur wenn ein Wert gefunden wurde wird dieser auch hinzugefügt

                    # Tansformation der Tag id wie beispielsweise 270 in seine Bedeutung
                    # siehe https://hugovk-pillow.readthedocs.io/en/stable/reference/ExifTags.html?utm_source=chatgpt.com
                    tag_name = ExifTags.TAGS.get(tag_id, tag_id)
                    exif_felder[tag_name] = wert

    except Exception:
        pass
    return exif_felder

# Funktion zur Extrahierung von XMP-Metadaten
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

def finde_xmp_elemente(element, pfad):
    xmp_elemente = []

    # <dc:creator> -> Elementname ist creator
    elementname = etree.QName(element.tag).localname.strip()

    # Falls ein Elementname vorhanden ist wird dieser weiterverarbeitet
    if elementname != "":
        if elementname in strukturierungs_tags:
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

def extrahiere_iptc_felder(dateipfad):
    iptc_daten = {}
    try:
        info = IPTCInfo(dateipfad, force=True)
        for tag_id, wert in info._data.items():
            if wert not in ("", [], b"unknown"):
                # ein vernünftiger Wert ist vorhanden
                if isinstance(wert, list):
                    listen_werte = []
                    for listen_wert in wert:
                        if isinstance(listen_wert, bytes):
                            listen_werte.append(listen_wert.decode("utf-8", errors="replace"))
                        else:
                            listen_werte.append(wert)
                    wert = " ".join(listen_werte)[:50]
                tag_name = IPTC_tag_mapping[tag_id]
                if isinstance(wert, bytes):
                    # Bytekonvertierung nötig
                    wert = wert.decode("utf-8", errors="replace")[:50]
                iptc_daten[tag_name] = wert
    except Exception:
        return None
    return iptc_daten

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
    }

    for dateiname in os.listdir(pfad):
        vollstaendiger_pfad = os.path.join(pfad, dateiname)

        try:
            with Image.open(vollstaendiger_pfad) as jpg_datei:
                
                # img.info und img.text zusammenfügen falls beide vorhanden sind
                if hasattr(jpg_datei, "text"):
                    combined = {**jpg_datei.info, **jpg_datei.text}
                else:
                    combined = jpg_datei.info

                # Loop über die Metadaten
                for key, value in combined.items():
                    metadaten_statistiken["img_info_keys"][key] += 1
                    if key not in ["exif", "xmp", "Raw profile type xmp", "icc_profile"]:
                        try:
                            metadaten_statistiken["img_info_values"][key][value] += 1
                        except:
                            pass

                    if key == "exif":

                        exif_daten = extrahiere_exif_felder(jpg_datei)
                        if exif_daten:
                            for key, value in exif_daten.items():
                                metadaten_statistiken["exif_keys"][key] += 1
                                metadaten_statistiken["exif_values"][key][value] += 1

                    if key == "xmp":

                        xmp_str = extrahiere_xmp_block(jpg_datei.info["xmp"])

                        if xmp_str:

                            xml_root = etree.fromstring(xmp_str.encode("utf-8"))

                            elemente = finde_xmp_elemente(xml_root, path="")

                            if elemente:

                                xmp_dataframe = pd.DataFrame(elemente)

                                # Sammeln der XMP Keys
                                path_counts = xmp_dataframe["pfad"].value_counts()

                                for path, count in path_counts.items():
                                    metadaten_statistiken["xmp_keys"][path] += count

                                # Für die XMP Werte werden zusätzlich zum Feldwert noch die Attribute erfasst
                                for index, row in xmp_dataframe.iterrows():
                                    path = row["pfad"]
                                    value = row["wer"]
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


            # IPTC Daten mit Standardzugehörigkeit mit eigener Funktion ermitteln
            iptc_daten = extrahiere_iptc_felder(vollstaendiger_pfad)
            if iptc_daten:

                metadaten_statistiken["iptc_file_count"] += 1
                for key, value in iptc_daten.items():
                    metadaten_statistiken["iptc_keys"][key] += 1
                    metadaten_statistiken["iptc_values"][key][value] += 1

        except Exception as e:
            print(f"Fehler bei Datei "{filename}": {e}")
            traceback.print_exc()

    print("\n")
    print("Anzahl der Metadatenfelder für alle JPG-Dateien insgesamt:")
    for key, count in metadaten_statistiken["img_info_keys"].most_common():
        print(f" - {key}: {count} Vorkommen")

    # IPTC separat ausgeben
    print(f"\nAnzahl der Dateien mit IPTC-Standard: {metadaten_statistiken["iptc_file_count"]}")

    print_top_felder_und_werte(name="img_info", keys_counter=metadaten_statistiken["img_info_keys"], values_dict=metadaten_statistiken["img_info_values"], 
                                field_top_n=20, value_top_n=3)
    print_top_felder_und_werte(name="exif", keys_counter=metadaten_statistiken["exif_keys"], values_dict=metadaten_statistiken["exif_values"], field_top_n=100, value_top_n=3)
    print_top_felder_und_werte(name="iptc", keys_counter=metadaten_statistiken["iptc_keys"], values_dict=metadaten_statistiken["iptc_values"], field_top_n=100, value_top_n=3)
    print_top_xmp_felder_werte_attribute(keys_counter=metadaten_statistiken["xmp_keys"], values_dict=metadaten_statistiken["xmp_values"], 
                                           field_top_n=20, value_top_n=3, attr_top_n=3)

def kombiniere_metadaten(dateipfad):

    ausgewaehlte_metadaten = {}

    for dateiname in os.listdir(dateipfad):

        ausgewaehlte_metadaten[dateiname] = {
            "Ersteller": set(),
            "Software": set(),
            "Urheberrecht": set(),
            "Kommentare": set(),
            "Kamerainformationen": set(),
            "Gefundene_Namen": set(),
            "Gefundene_neue_Namen": set(),
            "Telefonnummern": set(),
            "E-Mails": set(),
            "Gefundene_Keywords": set(),
        }

        vollstaendiger_dateipfad = os.path.join(dateipfad, dateiname)
        try:
            with Image.open(vollstaendiger_dateipfad) as jpg_datei:
                for key in jpg_datei.info.keys():
                    if key == "comment" and jpg_datei.info["comment"].strip() != "":
                        ausgewaehlte_metadaten[dateiname]["Kommentare"].add(jpg_datei.info["comment"])
                        felder = finde_namen_emails_telefonnummern(str(jpg_datei.info["comment"]))
                        if felder["names"]:
                            ausgewaehlte_metadaten[dateiname]["Gefundene_Namen"].update(felder["names"])
                        if felder["phone_numbers"]:
                            ausgewaehlte_metadaten[dateiname]["Telefonnummern"].update(felder["phone_numbers"])
                        if felder["emails"]:
                            ausgewaehlte_metadaten[dateiname]["E-Mails"].update(felder["emails"])
                        wörter = jpg_datei.info["comment"].lower().split()
                        for wort in wörter:
                            if wort in keywords:
                                ausgewaehlte_metadaten[dateiname]["Gefundene_Keywords"].add(wort)

                    if key == "exif" and jpg_datei.info["exif"].strip() != "":
                        # Exif wurde außerhalb des Standards gefunden

                        exif_daten = extrahiere_exif_felder(jpg_datei)
                        if exif_daten:
                            Make = None
                            Model = None
                            for key in exif_daten:
                                if key == "Artist":
                                     ausgewaehlte_metadaten[dateiname]["Ersteller"].add(exif_daten[key])
                                if key == "Copyright":
                                     ausgewaehlte_metadaten[dateiname]["Urheberrecht"].add(exif_daten[key])
                                if key == "Make":
                                     Make = exif_daten[key]
                                if key == "Model":
                                     Model = exif_daten[key]
                                if key == "ImageDescription":
                                    
                                    if "Ã¤" in exif_daten[key]:
                                    # Formatierungsprobleme wie "WestfÃ¤lische Hochschule" korrigieren. Ist nicht überall nötig aber kann verwendet
                                    # werden wenn solche Formatierungsfehler in der Ausgabe erkannt werden
                                        exif_daten[key] = exif_daten[key].encode("latin-1").decode("utf-8")

                                    felder = finde_namen_emails_telefonnummern(exif_daten[key])
                                    if felder["names"]:
                                        ausgewaehlte_metadaten[dateiname]["Gefundene_Namen"].update(felder["names"])
                                    if felder["phone_numbers"]:
                                        ausgewaehlte_metadaten[dateiname]["Telefonnummern"].update(felder["phone_numbers"])
                                    if felder["emails"]:
                                        ausgewaehlte_metadaten[dateiname]["E-Mails"].update(felder["emails"])
                                    wörter = exif_daten[key].lower().split()
                                    for wort in wörter:
                                        if wort in keywords:
                                            ausgewaehlte_metadaten[dateiname]["Gefundene_Keywords"].add(wort)
                                if key == "Software":
                                     ausgewaehlte_metadaten[dateiname]["Software"].add(exif_daten[key])
                            Make_and_Model = ""
                            if Make and Model:
                                Make_and_Model = Make + Model
                            if Make_and_Model != "":
                                ausgewaehlte_metadaten[dateiname]["Kamerainformationen"].add(Make_and_Model)
                    if key == "xmp" and jpg_datei.info["xmp"].strip() != "":
                        # xmp wurde außerhalb des Standards gefunden
                        xmp_block = extrahiere_xmp_block(jpg_datei.info["xmp"])
                        if xmp_block:
                            xmp_block = xmp_block.replace("\r\n", "\n").replace("\r", "\n")
                            xml_root = etree.fromstring(xmp_block.encode("utf-8"))
                            xmp_elemente = finde_xmp_elemente(xml_root, path="")
                            
                            dataframe_xmp = pd.DataFrame(xmp_elemente)
                            # Zähle Vorkommen der Elemente ohne Pfadangabe
                            for _, row in dataframe_xmp.iterrows():
                                pfad = row["pfad"]
                                wert = row["wer"]

                                if pfad == "creator":
                                    ausgewaehlte_metadaten[dateiname]["Ersteller"].add(wert)
                                if pfad == "rights":
                                    ausgewaehlte_metadaten[dateiname]["Urheberrecht"].add(wert)
                                if pfad == "subject":
                                    ausgewaehlte_metadaten[dateiname]["Kommentare"].add(wert)
                                    felder = finde_namen_emails_telefonnummern(str(wert))
                                    if felder["names"]:
                                        ausgewaehlte_metadaten[dateiname]["Gefundene_Namen"].update(felder["names"])
                                    if felder["phone_numbers"]:
                                        ausgewaehlte_metadaten[dateiname]["Telefonnummern"].update(felder["phone_numbers"])
                                    if felder["emails"]:
                                        ausgewaehlte_metadaten[dateiname]["E-Mails"].update(felder["emails"])
                                    wörter = wert.lower().split()
                                    for wort in wörter:
                                        if wort in keywords:
                                            ausgewaehlte_metadaten[dateiname]["Gefundene_Keywords"].add(wort)
                                if pfad == "description":
                                    ausgewaehlte_metadaten[dateiname]["Kommentare"].add(wert)
                                    felder = finde_namen_emails_telefonnummern(wert)
                                    if felder["names"]:
                                        ausgewaehlte_metadaten[dateiname]["Gefundene_Namen"].update(felder["names"])
                                    if felder["phone_numbers"]:
                                        ausgewaehlte_metadaten[dateiname]["Telefonnummern"].update(felder["phone_numbers"])
                                    if felder["emails"]:
                                        ausgewaehlte_metadaten[dateiname]["E-Mails"].update(felder["emails"])
                                    wörter = wert.lower().split()
                                    for wort in wörter:
                                        if wort in keywords:
                                            ausgewaehlte_metadaten[dateiname]["Gefundene_Keywords"].add(wort)
                                if pfad == "SerialNumber":
                                    ausgewaehlte_metadaten[dateiname]["Kamerainformationen"].add(wert)
                                if pfad == "CreatorTool":
                                    ausgewaehlte_metadaten[dateiname]["Software"].add(wert)
                                # IPTC Daten mit Standardzugehörigkeit mit eigener Funktion ermitteln

            iptc_data = extrahiere_iptc_felder(vollstaendiger_dateipfad)
            if iptc_data:
                for key in iptc_data:
                    if iptc_data[key].strip() != "":
                        if key == "By-Line":
                            ausgewaehlte_metadaten[dateiname]["Ersteller"].add(iptc_data[key])
                        if key == "Copyright Notice":
                            ausgewaehlte_metadaten[dateiname]["Urheberrecht"].add(iptc_data[key])
                        if key == "Caption/Abstrac":
                            ausgewaehlte_metadaten[dateiname]["Kommentare"].add(iptc_data[key])
                            felder = finde_namen_emails_telefonnummern(iptc_data[key])
                            if felder["names"]:
                                ausgewaehlte_metadaten[dateiname]["Gefundene_Namen"].update(felder["names"])
                            if felder["phones"]:
                                ausgewaehlte_metadaten[dateiname]["Telefonnummern"].update(felder["phone_numbers"])
                            if felder["emails"]:
                                ausgewaehlte_metadaten[dateiname]["E-Mails"].update(felder["emails"])
                            wörter = iptc_data[key].lower().split()
                            for wort in wörter:
                                if wort in keywords:
                                    ausgewaehlte_metadaten[dateiname]["Gefundene_Keywords"].add(wort)

        except Exception as e:
            print(f"Fehler bei Datei "{filename}": {e}")
            traceback.print_exc()

    # Für die Ausgabe von Beispieldaten
    Haeufigkeiten = {
        "Ersteller": Counter(),
        "Software": Counter(),
        "Urheberrecht": Counter(),
        "Kommentare": Counter(),
        "Kamerainformationen": Counter(),
        "Gefundene_Namen": Counter(),
        "Gefundene_neue_Namen": Counter(),
        "Telefonnummern": Counter(),
        "E-Mails": Counter(),
        "Gefundene_Keywords": Counter(),
    }

    # Hier wird gezählt, wie oft jedes Feld befüllt ist
    Vorkommensanzahl_Metadaten = Counter()

    for metadaten in ausgewaehlte_metadaten.values():
        for feld, inhalt in metadaten.items():
            if inhalt:
                Vorkommensanzahl_Metadaten[feld] += len(inhalt)
                for i in inhalt:
                    Haeufigkeiten[feld][i] += 1

    # Beispieldaten
    for feld, counter in Haeufigkeiten.items():
        print(f"Feld: {feld} (insgesamt {sum(counter.values())} Einträge)")
        for wert, anzahl in counter.most_common(3):
            print(f"  {wert}: {anzahl}x")
        print()

    # Sortierte Ausgabe
    print("Felder nach Häufigkeit der Befüllung (absteigend sortiert):\n")
    for feld, anzahl in Vorkommensanzahl_Metadaten.most_common():
        print(f"{feld}: {anzahl} Dateien")

    kombi_autor_keywords = 0
    kombi_autor_kamera = 0 
    kombi_autor_email = 0 
    kombi_autor_telefon = 0 
    kombi_autor_software = 0

    for metadaten in ausgewaehlte_metadaten.values():
        if metadaten["Ersteller"] and metadaten["Gefundene_Keywords"]:
            kombi_autor_keywords += (len(metadaten["Ersteller"]) * len(metadaten["Gefundene_Keywords"]))
        if metadaten["Ersteller"] and metadaten["Kamerainformationen"]:
            kombi_autor_kamera += (len(metadaten["Ersteller"]) * len(metadaten["Kamerainformationen"]))
        if metadaten["Ersteller"] and metadaten["E-Mails"]:
             kombi_autor_email += (len(metadaten["Ersteller"]) * len(metadaten["E-Mails"]))
        if metadaten["Ersteller"] and metadaten["Telefonnummern"]:
            kombi_autor_telefon += (len(metadaten["Ersteller"]) * len(metadaten["Telefonnummern"]))
        if metadaten["Ersteller"] and metadaten["Software"]:
            kombi_autor_software += (len(metadaten["Ersteller"]) * len(metadaten["Software"]))

    # Ausgabe
    print("\nVorhandene Kombinationen:")
    print(f"Kombinationen von Autor und Keywords: {kombi_autor_keywords}")
    print(f"Kombinationen von Autor und Kameraeinformationen {kombi_autor_kamera}")
    print(f"Kombinationen von Autor und E-Mails: {kombi_autor_email}")
    print(f"Kombinationen von Autor und Telefonnummern: {kombi_autor_telefon}")
    print(f"Kombinationen von Autor und Software: {kombi_autor_software}")

if __name__ == "__main__":
    dateipfad = r"C:\Users\Julian\Desktop\Bachelorarbeit\WHS_Statistiken\downloads\jpg"
    zähle_metadaten_vorkommen(dateipfad)
    kombiniere_metadaten(dateipfad)