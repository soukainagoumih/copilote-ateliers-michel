# Évaluation du module agent

- Date : 17/12/2026 10:40
- Modèle : gemini-3.5-flash-lite
- Référentiel : excel

## Questions au référentiel

| # | Question | Réponse juste | Source attendue | Durée | Réponse |
|---|---|---|---|---|---|
| 1 | Quelle TVA pour la baie alu des Gaudin ? Maison de 1978. | ✅ | ✅ | 9.7 s | Le taux de TVA applicable pour la baie coulissante alu (`KL-BAIE-ALU-02`) posée dans la maison de 1978 des Gaudin est de **5,5 %**.  Justification : Uw 1,4 <= 1,4 et logement de plus de 2 ans.  Source : RGE-BAIE-02, KL-B |
| 2 | Quels fournisseurs ont un accord actif ? | ✅ | ✅ | 8.7 s | Fournisseurs avec un accord actif : - K-Line (remise : 8 %, fin : 2026-12-31, statut : expire_bientot) - Deceuninck (remise : 5 %, fin : 2026-12-31, statut : expire_bientot) - Bubendorff (remise : 6 %, fin : 2026-12-31,  |
| 3 | Le volet roulant solaire Bubendorff donne-t-il droit à la TVA à 5,5 % ? | ✅ | ✅ | 9.9 s | Le volet roulant solaire Bubendorff (référence VR-SOLAIRE-BUB-08) ne donne pas droit à la TVA à 5,5 %, mais à la TVA au taux intermédiaire de 10 %.  Justification : Le Delta R de 0.22 ne respecte pas le seuil > 0.22 requ |
| 4 | Quelle TVA pour un dressing sur mesure ? | ✅ | ✅ | 2.9 s | Le taux de TVA applicable pour un dressing sur mesure est de **20 %** (taux normal), s'appliquant aux travaux neufs et aux prestations d'agencement mobilier pur (dressings, meubles sur mesure).   Mention à porter sur le  |
| 5 | Combien d'heures de pose pour une porte d'entrée en chêne massif ? | ✅ | ✅ | 1.2 s | La pose d'une porte d'entrée en chêne massif nécessite 5 heures.  Source : BOIS-PORTE-MASSIF-07 |
| 6 | Quelle majoration pour un chantier au 3e étage sans ascenseur ? | ✅ | ✅ | 3.7 s | Pour un chantier au 3e étage sans ascenseur, la majoration est de 15 % du temps de main-d'œuvre. Mention à porter au devis : *Supplément logistique et manutention étage élevé sans ascenseur (+15% temps MO)*.  Source : MA |
| 7 | Quel est le prix de vente HT de la fenêtre PVC oscillo-battant ? | ✅ | ✅ | 2.7 s | Le prix de vente HT de la fenêtre 1 vantail oscillo-battant PVC (référence PVC-OSCILLO-015) est de 319,20 € HT.  Source : PVC-OSCILLO-015 |
| 8 | L'accord avec Millet est-il encore valable ? | ✅ | ✅ | 1.7 s | L'accord avec Millet Portes & Fenêtres n'est plus valable : il a expiré le 30 juin 2026.  Source : Millet Portes & Fenêtres |
| 9 | Fenêtre PVC 2 vantaux dans un logement construit en 2025 : quelle TVA ? | ✅ | ✅ | 8.3 s | Pour une fenêtre PVC 2 vantaux (référence PVC-FEN-CONF-04) dans un logement construit en 2025 (logement de moins de 2 ans, assimilé à des travaux neufs), le taux de TVA applicable est de **20 %**.  Source : TVA-NEUF-AGEN |
| 10 | Quelle remise ai-je chez K-Line et jusqu'à quand ? | ✅ | ✅ | 6.8 s | Chez K-Line, vous bénéficiez d'une remise de 8 % jusqu'au 31/12/2026.  Source : K-Line |

**Score : 10/10** (réponse juste ET source attendue)

## Notes de chantier -> fiche

| Note | Ouvrages attendus | Ouvrages extraits | Corrects | Durée pré-devis complet |
|---|---|---|---|---|
| note_01.txt | 1× baie_coulissante alu, 1× fenetre pvc, 3× volet_roulant inconnu | 1× baie_coulissante alu, 1× fenetre pvc, 3× volet_roulant inconnu | 3/3 | 5.9 s |
| note_02.txt | 4× fenetre pvc | 4× fenetre pvc | 1/1 | 1.5 s |
| note_03.txt | 12× fenetre alu, 6× porte_entree inconnu | 12× fenetre alu, 6× porte_entree inconnu | 2/2 | 1.6 s |
| note_04.txt | 1× porte_entree alu, 1× volet_battant bois | 1× porte_entree alu, 1× volet_battant bois | 2/2 | 5.9 s |

**Score : 8/8** groupes d'ouvrages (type, matériau, quantité) corrects

## Factures scannées

| Facture | Champs justes | Durée | Erreurs |
|---|---|---|---|
| scan_DOC_20260156.jpg | 14/14 | 7.1 s | — |
| scan_DOC_20260452.jpg | 18/18 | 5.7 s | — |
| scan_IMG_20260256.jpg | 14/14 | 3.5 s | — |
| scan_IMG_20260569.jpg | 14/14 | 2.4 s | — |
| scan_Numérisation_20260392.jpg | 12/12 | 1.9 s | — |
| scan_Numérisation_20260695.jpg | 14/14 | 3.0 s | — |

**Score : 86/86** champs lus correctement
