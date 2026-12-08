"""Observabilite, conservation et tracabilite (mission OBS01).

Modules :

- ``journal`` : journal structure des acquisitions (JSON Lines, versionne) ;
- ``manifest`` : inventaire verifie, non destructif, des catalogues et caches ;
- ``stats`` : statistiques d'acquisition et cartes de densite HEALPix ;
- ``benchmarks`` : magasin de mesures de performance avec protocole ;
- ``layout`` : espaces de stockage, capacite et besoin de sauvegarde.

Regle commune : aucune mesure n'est inventee. Ce qui n'est pas disponible est
declare indisponible, avec sa raison.
"""
