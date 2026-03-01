import os
import fitz
from collections import Counter, defaultdict
from pypdf import PdfReader
from lxml import etree
import re
import spacy
import pandas as pd

nlp = spacy.load("de_core_news_md")

# Liste von Elementnamen die bei der XMP-Analyse geskipped werden sollen da sie nur eine strukturierende Funktion haben
strukturierungs_tags = {"xmpmeta", "RDF", "Description", "Alt", "Seq", "Bag", "List", "li"}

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

def zähle_metadaten_vorkommen(dateipfad):

    metadaten_statistiken = {
        "img_info_keys": Counter(),                # Die Anzahl der Exif und XMP Felder sind in diesen Werten enthalten
        "xmp_keys": Counter(),

        "img_info_values": defaultdict(Counter),
        "xmp_values": defaultdict(dict),
    }

    for dateiname in os.listdir(dateipfad):

        vollstaendiger_dateipfad = os.path.join(dateipfad, dateiname)

        try:
            doc = fitz.open(vollstaendiger_dateipfad)
            info = doc.metadata

            for key, wert in info.items():
                if wert:
                    metadaten_statistiken["img_info_keys"][key] += 1
                    metadaten_statistiken["img_info_values"][key][wert] += 1    

            doc.close()
        except Exception as e:
            #print(e)
            continue

        try:
            with open(vollstaendiger_dateipfad, "rb") as fd:
                reader = PdfReader(fd)
                root = reader.xmp_metadata.rdf_root
                xml_str = root.toxml()
                xml_root = etree.fromstring(xml_str.encode("utf-8"))
                xmp_elemente = finde_xmp_elemente(xml_root, pfad="")
                if xmp_elemente:

                    dataframe_xmp_elemente = pd.DataFrame(xmp_elemente)

                    # Sammeln der XMP Keys
                    path_counts = dataframe_xmp_elemente["pfad"].value_counts()

                    for pfad, count in path_counts.items():
                        metadaten_statistiken["xmp_keys"][pfad] += count

                    #Für die XMP Werte werden zusätzlich zum Feldwert noch die Attribute erfasst
                    for index, row in dataframe_xmp_elemente.iterrows():
                        pfad = row["pfad"]
                        wert = row["wert"]
                        attribute = row["attribute"]  # List of dicts

                        # Initialize nested dicts if needed
                        if pfad not in metadaten_statistiken["xmp_values"]:
                            metadaten_statistiken["xmp_values"][pfad] = {}

                        if wert not in metadaten_statistiken["xmp_values"][pfad]:
                            metadaten_statistiken["xmp_values"][pfad][wert] = {
                                                                            "zaehler": 1,            
                                                                            "attribute": Counter()
                                                                        }
                        else:
                            metadaten_statistiken["xmp_values"][pfad][wert]["zaehler"] += 1

                        # Count each attribute by name
                        for attr in attribute:
                            attr_name = attr.get("name")
                            metadaten_statistiken["xmp_values"][pfad][wert]["attribute"][attr_name] += 1

        except Exception as e:
            #print(e)
            continue

    print("\n")
    print("Anzahl der Metadatenfelder für alle Dateien insgesamt (absteigend sortiert):")
    for key, count in metadaten_statistiken["img_info_keys"].most_common():
        print(f" - {key}: {count} Dateien")


    print_top_felder_und_werte(name="img_info", feldnamen_counter=metadaten_statistiken["img_info_keys"], werte=metadaten_statistiken["img_info_values"], 
                            felder_top_n=10, werte_top_n=3)
    print_top_xmp_felder_werte_attribute(feldnamen_counter=metadaten_statistiken["xmp_keys"], werte=metadaten_statistiken["xmp_values"], 
                                           felder_top_n=20, werte_top_n=3, attribute_top_n=3)


def kombiniere_metadaten(dateipfad):

    ausgewaehlte_metadaten = {}

    # Verarbeitung aller PDF-Dateien im angegebenen Ordner
    for dateiname in os.listdir(dateipfad):

        ausgewaehlte_metadaten[dateiname] = {
            "Software": set(),
            "Ersteller": set(),
            "Thema": set(),
            "Zusätzliche_Titelinformationen": set(),
            "Firma": set(),
            "Dateipfad": set(),
            "Verschlüsselungsalgorithmus": set(),
            "Schlüsselwörter": set(),
            "Gefundene_Namen": set(),
            "Telefonnummern": set(),
            "E-Mails": set(),
            "Gefundene_Keywords": set(),
        }

        vollstaendiger_dateipfad = os.path.join(dateipfad, dateiname)

         # Klassische PDF-Metadaten extrahieren
        try:
            doc = fitz.open(vollstaendiger_dateipfad)
            info = doc.metadata

            for key, wert in info.items():
                if wert:
                    if key == "producer" or key == "creator":
                        ausgewaehlte_metadaten[dateiname]["Software"].add(wert)
                    if key == "author":
                        ausgewaehlte_metadaten[dateiname]["Ersteller"].add(wert)
                    if key == "subject":
                        ausgewaehlte_metadaten[dateiname]["Thema"].add(wert)
                    if key == "title":
                        ausgewaehlte_metadaten[dateiname]["Zusätzliche_Titelinformationen"].add(wert)
                        felder = finde_namen_emails_telefonnummern(wert)
                        if felder["namen"]:
                            ausgewaehlte_metadaten[dateiname]["Gefundene_Namen"].update(felder["namen"])
                        if felder["telefon_nummern"]:
                            ausgewaehlte_metadaten[dateiname]["Telefonnummern"].update(felder["telefon_nummern"])
                        if felder["emails"]:
                            ausgewaehlte_metadaten[dateiname]["E-Mails"].update(felder["emails"])
                        words = wert.lower().split()
                        matches = [word for word in words if word in keywords]
                        for match in matches:
                            ausgewaehlte_metadaten[dateiname]["Gefundene_Keywords"].update(match)
                    if key == "encryption":
                        ausgewaehlte_metadaten[dateiname]["Verschlüsselungsalgorithmus"].add(wert)
                    if key == "keywords":
                        ausgewaehlte_metadaten[dateiname]["Schlüsselwörter"].add(wert)
            doc.close()

        except Exception as e:
            print(e)
            continue

        # XMP-Metadaten extrahieren
        try:
            with open(vollstaendiger_dateipfad, "rb") as fd:
                reader = PdfReader(fd)
                root = reader.xmp_metadata.rdf_root
                xml_str = root.toxml()
                xml_root = etree.fromstring(xml_str.encode("utf-8"))
                xmp_elemente = finde_xmp_elemente(xml_root, pfad="")

                # ohne Angaben wie namespace
                if xmp_elemente:
                    dataframe_xmp_elemente = pd.DataFrame(xmp_elemente)

                    #Für die XMP Werte werden zusätzlich zum Feldwert noch die Attribute erfasst
                    for index, row in dataframe_xmp_elemente.iterrows():
                        pfad = row["pfad"]
                        wert = row["wert"]

                        if pfad == "History/softwareAgent" or pfad == "Producer":
                            ausgewaehlte_metadaten[dateiname]["Software"].add(wert)
                        if pfad == "creator":
                            ausgewaehlte_metadaten[dateiname]["Ersteller"].add(wert)
                        if pfad == "title":
                            ausgewaehlte_metadaten[dateiname]["Zusätzliche_Titelinformationen"].add(wert)
                            felder = finde_namen_emails_telefonnummern(wert)
                            if felder["namen"]:
                                ausgewaehlte_metadaten[dateiname]["Gefundene_Namen"].update(felder["namen"])
                            if felder["telefon_nummern"]:
                                ausgewaehlte_metadaten[dateiname]["Telefonnummern"].update(felder["telefon_nummern"])
                            if felder["emails"]:
                                ausgewaehlte_metadaten[dateiname]["E-Mails"].update(felder["emails"])
                            words = wert.lower().split()
                            matches = [word for word in words if word in keywords]
                            for match in matches:
                                ausgewaehlte_metadaten[dateiname]["Gefundene_Keywords"].update(match)
                        if pfad == "Company":
                            ausgewaehlte_metadaten[dateiname]["Firma"].add(wert)
                        if pfad == "Manifest/reference/filePath":
                            ausgewaehlte_metadaten[dateiname]["Dateipfad"].add(wert)

        except Exception as e:
            print(e)
            continue

    # Für die Ausgabe von Beispieldaten
    Haeufigkeiten = {
        "Software": Counter(),
        "Ersteller": Counter(),
        "Thema": Counter(),
        "Zusätzliche_Titelinformationen": Counter(),
        "Firma": Counter(),
        "Dateipfad": Counter(),
        "Verschlüsselungsalgorithmus": Counter(),
        "Schlüsselwörter": Counter(),
        "Gefundene_Namen": Counter(),
        "Telefonnummern": Counter(),
        "E-Mails": Counter(),
        "Gefundene_Keywords": Counter(),
    }

    # Hier wird gezählt, wie oft jedes Feld befüllt ist
    Vorkommensanzahl_Metadaten = Counter()

    for daten in ausgewaehlte_metadaten.values():
        for feld, inhalt in daten.items():
            if inhalt:
                Vorkommensanzahl_Metadaten[feld] += len(inhalt)
                for i in inhalt:
                    if i.strip() != "":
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
    kombi_autor_firma = 0
    kombi_autor_software = 0
    kombi_autor_dateipfad = 0
    kombi_autor_verschluesselungsalgorithmus = 0
    kombi_firma_thema = 0
    kombi_firma_software = 0

    for data in ausgewaehlte_metadaten.values():
        if data["Ersteller"] and data["Firma"]:
            kombi_autor_firma  += (len(data["Ersteller"]) * len(data["Firma"]))
        if data["Ersteller"] and data["Software"]:
            kombi_autor_software  += (len(data["Ersteller"]) * len(data["Software"]))
        if data["Ersteller"] and data["Dateipfad"]:
            kombi_autor_dateipfad  += (len(data["Ersteller"]) * len(data["Dateipfad"]))
        if data["Ersteller"] and data["Verschlüsselungsalgorithmus"]:
            kombi_autor_verschluesselungsalgorithmus  += (len(data["Ersteller"]) * len(data["Verschlüsselungsalgorithmus"]))
        if data["Firma"] and data["Thema"]:
             ombi_firma_thema  += (len(data["Firma"]) * len(data["Thema"]))
        if data["Firma"] and data["Software"]:
            kombi_firma_software  += (len(data["Firma"]) * len(data["Software"]))
            
    # Ausgabe
    print("\nGefundene Kombinationen:")
    print(f"Kombinationen von Ersteller und Firma: {kombi_autor_firma}")
    print(f"Kombinationen von Ersteller und Software: {kombi_autor_software}")
    print(f"Kombinationen von Ersteller und Dateipfad: {kombi_autor_dateipfad}")
    print(f"Kombinationen von Ersteller und Verschlüsselungsalgorithmus: {kombi_autor_verschluesselungsalgorithmus}")
    print(f"Kombinationen von Firma und Thema: {kombi_firma_thema}")
    print(f"Kombinationen von Firma und Software: {kombi_firma_software}")


if __name__ == "__main__":
    folder_path = r"C:\Users\Julia\Desktop\Bachelorarbeit\WHS_Statistiken\downloads\pdf2"
    zähle_metadaten_vorkommen(folder_path)
    kombiniere_metadaten(folder_path)
