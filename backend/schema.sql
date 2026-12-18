-- Compatible PostgreSQL (Neon) et SQLite (en local).

DROP TABLE IF EXISTS accord_fournisseur;
DROP TABLE IF EXISTS ecriture_compta;
DROP TABLE IF EXISTS pose;
DROP TABLE IF EXISTS devis;
DROP TABLE IF EXISTS client;

CREATE TABLE client (
    id  INTEGER PRIMARY KEY,
    nom VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE devis (
    numero      VARCHAR(10) PRIMARY KEY,
    date_devis  DATE NOT NULL,
    client_id   INTEGER NOT NULL REFERENCES client (id),
    ville       VARCHAR(100) NOT NULL,
    objet       TEXT NOT NULL,
    montant     NUMERIC(10, 2) NOT NULL,
    tva         NUMERIC(4, 2),            -- NULL : taux inconnu
    mention_rge BOOLEAN NOT NULL,
    statut      VARCHAR(20) NOT NULL,
    relance     BOOLEAN NOT NULL,
    remarque    TEXT
);

CREATE TABLE pose (
    id             INTEGER PRIMARY KEY,
    semaine        INTEGER NOT NULL,
    jour           VARCHAR(10) NOT NULL,
    equipe         VARCHAR(50) NOT NULL,
    client_id      INTEGER NOT NULL REFERENCES client (id),
    ville          VARCHAR(100) NOT NULL,
    ouvrage        VARCHAR(100) NOT NULL,
    heures_prevues NUMERIC(5, 2) NOT NULL,
    heures_reelles NUMERIC(5, 2),         -- NULL : heures non saisies
    note           TEXT
);

CREATE TABLE ecriture_compta (
    id             INTEGER PRIMARY KEY,
    journal        VARCHAR(2) NOT NULL,   -- VE ventes, AC achats, BQ banque
    date_ecriture  DATE NOT NULL,
    compte         VARCHAR(10) NOT NULL,
    libelle_compte VARCHAR(100) NOT NULL,
    piece          VARCHAR(20) NOT NULL,
    libelle        VARCHAR(100) NOT NULL,
    debit          NUMERIC(10, 2) NOT NULL,
    credit         NUMERIC(10, 2) NOT NULL
);

CREATE TABLE accord_fournisseur (
    fournisseur VARCHAR(100) PRIMARY KEY,
    actif       BOOLEAN NOT NULL,
    remise_pct  NUMERIC(5, 2) NOT NULL,
    date_fin    DATE NOT NULL
);
