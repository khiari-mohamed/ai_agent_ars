# **ARS Agent IA — VoIP / Téléphonie** 

Fiche de collecte des prérequis (version synthétique) 

Réunion du 11/11/2026  •  Projet : assistant vocal en tunisien (Derja) 

**Objectif :** obtenir de l'équipe IT / téléphonie / opérateur toutes les informations nécessaires pour connecter l'assistant vocal à la téléphonie IP et recevoir des appels entrants pour la démonstration. 

**Périmètre de la démo :** appel entrant → audio de l'appelant → reconnaissance vocale (STT) → moteur conversationnel avec contexte → synthèse vocale (TTS) → audio renvoyé à l'appelant. 

### **Important** 

Les valeurs techniques ci-dessous sont des **valeurs de référence à proposer** , pas à imposer. L'opérateur et l'équipe réseau confirment les codecs, fréquences, ports, protocoles, adresses et règles de sécurité réellement supportés. **Ne jamais deviner une plage RTP ni une adresse IP.** 

## **1. Architecture : qui fournit quoi ?** 

**Scénario à faire confirmer :** IP-PBX existant (Asterisk, FreePBX, 3CX, Cisco, Avaya, Yeastar…) • trunk SIP fourni directement par l'opérateur • accès SIP via un SBC • passerelle VoIP / GSM • assistant connecté comme extension SIP, destination de trunk ou interface média/API • PBX/SBC administré par ARS, l'opérateur ou un prestataire. 

**1.** Quel est le chemin exact d'un appel entrant, du numéro public au serveur de l'assistant ? : **PSTN** -> **CPE Ooredoo ->Voice Gateway Cisco->Cisco Call Manager->Serveur IA** 

**2.** Quel équipement termine la session SIP : PBX, SBC ou serveur opérateur ? : **IPBX Cisco Call Manager** 

**3.** ARS peut-elle créer une extension ou une destination dédiée à l'assistant ? : **OUI** 

**4.** Un DID de test peut-il être routé vers elle sans toucher au standard de production ? : **36200201** 

**5.** Qui configure, et qui est disponible le jour de l'intégration ? : **DSI ARS** 

**Schéma cible :** Appelant → réseau opérateur / PSTN → trunk SIP / SBC opérateur → IP-PBX ARS (si présent) → extension / route dédiée IA → passerelle média / connecteur téléphonie → STT → orchestrateur IA + contexte → TTS → audio vers l'appelant. Le connecteur média peut être intégré au PBX ou séparé : confirmer la méthode disponible avant de choisir l'implémentation. 

## **2. Opérateur et contrat téléphonique** 

|**Thème**|**À obtenir**|
|---|---|
|**Contacts et support**|Opérateur et intégrateur éventuel ; contact technique (pas seulement commercial) ; référence du contrat /<br>service SIP ; conditions de support et horaires d'escalade en cas d'incident :**Ooredoo**|
|**Type d'accès**|Trunk SIP, SIP sur MPLS/VPN, SIP sur Internet, accès privé, autre :**Trunk SIP**|
|**Numéros**|Numéro principal ; DID de test ; DID routables vers l'assistant ; plan de numérotation (+216…, 0…,<br>extension) ; présentation du numéro appelant (CLI) : transmis, masqué ou réécrit :**36200201**|
|**Limites du contrat**|Canaux / appels simultanés ; limite d'appels par seconde (CPS) ; durée maximale et facturation ;<br>restrictions d'appels entrants/sortants et destinations autorisées :**30 appels simultanés**|
|**Mise en service**|Procédure d'ouverture d'un numéro de test et délai|



**À demander explicitement :** un numéro de test isolé de la production, routé vers une destination dédiée à l'assistant. 

ARS Agent IA — Prérequis VoIP / téléphonie — page 1 

## **3. Identifiants SIP et signalisation** 

Demander une fiche de configuration officielle : 

|**Paramètre**|**Information à obtenir**|
|---|---|
|**Adresses**|Registrar, proxy / outbound proxy, SBC (FQDN ou IP):**IPBX** **Cisco Call Manager**|
|**Port et transport**|Port exact ; UDP, TCP ou TLS ; domaine SIP / realm :**5060 TCP,  5061 TLS**|
|**Authentification**|Par IP, digest, certificat ou mécanisme propriétaire ; identifiant et mot de passe transmis uniquement par<br>canal sécurisé  :**Par IP**|
|**Compte**|Extension / compte dédié ; REGISTER ou trunk IP-auth ; expiration d'enregistrement ; keep-alive<br>(méthode et intervalle)|
|**Comportement**|Méthodes SIP supportées (INVITE, ACK, BYE, CANCEL, OPTIONS, REFER…) ; session timers ;<br>DTMF (RFC 4733, SIP INFO…) ; early media ; format et règles du Caller ID|



**Ports usuels, à confirmer et jamais à ouvrir sans validation :** UDP/TCP 5060 (SIP non chiffré, seulement si l'architecture l'exige) ; TCP 5061 (SIP sur TLS) ; le port réel peut différer. **Sécurité recommandée :** SIP-TLS si supporté, authentification robuste ou filtrage IP strict ; ne jamais exposer un compte SIP à Internet sans contrôle d'accès. 

## **4. Audio RTP / SRTP : ports, codecs, fréquences** 

C'est le point essentiel pour que l'assistant entende et parle correctement. 

|**Point**|**À demander**|
|---|---|
|**Plage RTP**|Plage UDP exacte utilisée par le PBX / SBC, et celle autorisée vers le serveur média de l'assistant. Ne pas<br>l'inventer ; faire valider le pare-feu dans les deux sens :**1024–65535 (UDP)**|
|**Sens et chiffrement**|Flux bidirectionnels ? SRTP (profil, échange de clés) ? :**Oui bidirectionnels , pour le moment RTP**|
|**Comportement du PBX**|Transcoding ou codec d'origine transmis ? RTP autorisé vers un serveur média externe ? :**codec d'origine**<br>**transmis , pas de serveur média externe**|
|**Serveur média**|IP / FQDN et IP source des flux :**média géré par le serveur lui-même Cisco Call Manager**|
|**Paramètres audio**|ptime (20 ms de départ, à confirmer) ; mono ; VAD / comfort noise ; équipement qui assure annulation<br>d'écho et contrôle du gain :**No VAD**|



|**Codec**|**Fréquence**|**Débit**|**Priorité**|
|---|---|---|---|
|**G.711 A-law (PCMA)**|8 kHz|64 kbit/s|Priorité 1 : standard PSTN en Tunisie|
|**G.711 μ-law (PCMU)**|8 kHz|64 kbit/s|Compatibilité, si supporté|
|**G.722**|16 kHz|64 kbit/s|Option wideband si toute la chaîne le supporte|
|**Opus**|8 à 48 kHz|Variable|Option WebRTC / média IP, pas une exigence du trunk PSTN|



**Départ recommandé :** G.711 A-law (PCMA), 8 kHz, mono. Demander si G.722 ou Opus existent de bout en bout, sans en dépendre pour la première démo ; désactiver les transcodages inutiles ; confirmer le ptime. 

### **Fréquence côté IA, à ne pas confondre avec la fréquence téléphonique :** 

- **Téléphonie PSTN :** 8 kHz, mono. 

- **STT :** vérifier le format attendu. Si Whisper attend du 16 kHz, convertir le flux 8 kHz en PCM mono 16 kHz (le rééchantillonnage ne recrée pas les fréquences absentes). 

- **TTS :** convertir l'audio produit vers le codec et la fréquence négociés (ex. PCMA 8 kHz). 

- **WebRTC navigateur :** Opus et fréquences plus élevées ; chaîne différente d'un appel PSTN. 

**À confirmer avec l'équipe IA :** formats d'entrée/sortie, PCM ou conteneur, fréquence, canaux, taille des chunks, protocole de streaming. 

ARS Agent IA — Prérequis VoIP / téléphonie — page 2 

## **5. Réseau, IP, VLAN et pare-feu** 

|**À fournir par l'équipe**<br>**réseau**|**Valeur demandée**|
|---|---|
|**Adresses IP**|IP publique du SBC / opérateur ; IP privée du PBX ; IP publique de sortie du site ; IP publique / FQDN et<br>IP privée du serveur IA :**IP privé IPBX 22.34.60.1/22.34.60.2**|
|**Réseau**|VLAN voix et serveurs (ID + sous-réseau) ; passerelle par défaut ; DNS ; NAT (oui/non + type) ; VPN /<br>MPLS (type, sous-réseaux, routes) :**Vlan Voix : 22 , DNS : 22.34.60.15 , Gateway : 22.34.60.254**|
|**Pare-feu**|Équipement, administrateur, procédure de changement ; IP sources autorisées (liste officielle opérateur /<br>SBC) ; IP destinations autorisées (PBX, serveur média, serveur IA) :**Fortigate 80F, DSI ARS**|



### **Règles à faire valider :** 

- SIP uniquement entre les IP et ports nécessaires ; RTP/SRTP uniquement sur la plage exacte confirmée ; routage retour et symétrie des flux vérifiés. 

- Comportement du NAT (et STUN/TURN si WebRTC) ; ne pas exposer le PBX ni le serveur média à tout Internet ; filtrage par IP et SBC en frontière si possible. 

- Le serveur IA joint les services nécessaires (LLM / TTS / STT) selon la politique de sécurité ARS ; accès DNS, NTP et certificats si TLS. 

|**Qualité voix (cibles indicatives, à**<br>**mesurer)**|**Cible**|
|---|---|
|**Latence réseau aller simple**|Idéalement < 150 ms|
|**Gigue (jitter)**|Idéalement < 30 ms|
|**Perte de paquets**|Idéalement < 1 %|
|**Priorisation RTP (QoS)**|Souvent DSCP EF (46) si la politique réseau le permet ; demander si le QoS est déjà<br>appliqué et si les marquages sont conservés|



**Bande passante :** G.711 = 64 kbit/s par sens et par appel (le débit IP réel est supérieur). Demander la bande passante garantie, le nombre d'appels simultanés garanti, les limitations par site ou VLAN, et une mesure de qualité aux heures de pointe. 

## **6. Fonctions téléphoniques** 

**Indispensables pour la première démo :** appel entrant vers un DID de test • routage vers une extension dédiée • décrochage automatique (ou après délai) • transmission du numéro appelant si autorisée • audio bidirectionnel simultané (full duplex) ou half-duplex documenté • détection de fin d'appel • gestion du silence et du timeout • raccrochage propre depuis l'application • gestion des erreurs SIP et des appels abandonnés. 

**À confirmer pour la suite :** DTMF • mise en attente / reprise • transfert vers un agent humain (SIP REFER ou équivalent PBX) • conférence • files d'attente et horaires • débordement vers un numéro de secours • enregistrement des appels si autorisé • transfert du contexte et résumé à l'agent. 

### **Question clé** 

Le PBX permet-il une **intégration média temps réel** (streaming audio bidirectionnel), ou seulement un routage d'appel SIP classique ? Un simple trunk SIP ne garantit pas que le serveur IA puisse recevoir et renvoyer l'audio en streaming. : **IPBX joue le rôle d’un serveur média** 

## **7. Interface d'intégration avec le PBX** 

**Interfaces à vérifier (disponibles et documentées ?) :** SIP trunk / extension • Asterisk ARI • Asterisk AMI (événements et contrôle, pas un flux audio) • AudioSocket / External Media / RTP bridge (Asterisk, versions compatibles) • WebSocket audio / API média propriétaire • SIPREC ou duplication média • API REST du PBX • événements d'appel (ringing, answered, hangup, transfer, failure). **:  IPBX Cisco Call Manager , Possibilité l’intégration avec SIP trunk , API REST** 

**À récupérer :** documentation de l'API, version du PBX, méthode de streaming audio, limites de sessions, procédure de test. **Ne pas choisir ARI, AudioSocket ou autre avant de connaître le PBX et sa version. : Version IPBX 12.5.1.16900-48** 

## **8. Capacité et dimensionnement** 

**À préciser :** appels simultanés (pilote et à terme) • canaux SIP • limite CPS • durée moyenne et maximale • DID disponibles • limites de débit audio / sessions média • limites du PBX, SBC et licence • capacité du serveur IA (CPU/GPU, mémoire, sessions STT/TTS simultanées) • politique de montée en charge. 

ARS Agent IA — Prérequis VoIP / téléphonie — page 3 

**Pilote :** un numéro de test et **un appel simultané** , puis augmentation après validation. Ne pas annoncer de capacité de production sans test de charge. : **30 Appels Simultanés / DID de TEST 36200201** 

## **9. Sécurité, confidentialité et conformité** 

- **Chiffrement et accès :** SIP-TLS et SRTP disponibles ? Certificats (autorité, renouvellement) ? Authentification par IP ou identifiants ; liste blanche d'IP. : **SIP-TLS SRTP oui Disponibles mais pour le moment n’est pas implémenté / Authentification par IP** 

- **Protection du trunk :** contre les appels frauduleux et l'usage non autorisé ; restrictions des destinations sortantes ; accès administrateur limité et journalisé. 

- **Secrets et journaux :** secrets chiffrés et stockés hors du code source ; journaux sans mots de passe, secrets SIP ni données personnelles inutiles. 

- **Enregistrements et transcriptions :** politique de conservation, information / consentement des appelants, procédure de suppression ou d'anonymisation. 

- **Données :** localisation des flux audio et des traitements IA ; **autorisation écrite d'ARS avant tout transfert d'audio ou de données vers un fournisseur externe.** 

**Ne jamais envoyer** identifiants SIP, mots de passe, clés privées ou certificats privés dans un document non sécurisé, un chat ou un dépôt Git. 

## **10. Tests avec l'équipe téléphonie** 

|**Test**|**Points à valider**|
|---|---|
|**Réseau et SIP**|Le FQDN du SBC est résolu ; le trunk / l'extension s'enregistre (si REGISTER) ; le PBX accepte une session<br>entrante ; l'appel atteint la destination de test ; RTP/SRTP dans les deux sens, aucun audio unidirectionnel ; pas<br>de coupure à 30 s ni au re-INVITE ; le raccrochage libère le canal|
|**Audio**|Appelant audible et intelligible ; réponse de l'assistant audible ; codec négocié = codec attendu ; niveau correct<br>sans saturation ; pas de silence permanent, grésillement ou coupure ; latence mesurée séparément (réseau, STT,<br>LLM, TTS, lecture)|
|**Conversation**|Salutation en tunisien ; question générale sur ARS ; phrase spontanée en Derja ; alternance Derja / français ;<br>demande de répétition ; plusieurs tours avec contexte ; silence puis reprise ; l'appelant raccroche pendant la<br>réponse ; réponse de secours si STT, LLM ou TTS est indisponible|
|**Critère de réuss**<br>demande en Derj|**ite :**un appel entrant réel arrive sur l'assistant, l'audio de l'appelant est reçu, l'assistant comprend une<br>a, répond de manière cohérente en Derja, et son audio est entendu par l'appelant.|



## **11. Plan de secours pour la démo** 

Si l'intégration PBX n'est pas prête : garder une **démo navigateur / WebRTC** fonctionnelle ; prévoir un numéro ou une extension temporaire si l'opérateur peut en fournir ; en dernier recours, un enregistrement clairement identifié comme préenregistré. **Ne jamais présenter une simulation comme un appel réellement intégré.** Documenter précisément le blocage (accès, routage, codec, pare-feu, flux média ou autorisation). 

## **12. Questions prioritaires (si la réunion est courte)** 

**1.** Quel PBX / SBC utilisez-vous, et quelle version ?   : **IPBX Cisco Call Manager version 12.5** 

**2.** Pouvez-vous fournir un DID de test et router les appels vers une extension dédiée à l'IA ? : **36200201** 

**3.** Le trunk utilise-t-il SIP UDP, TCP ou TLS, sur quelle IP / FQDN et quel port ? : **SIP TCP** 

**4.** Quel codec est négocié ? Peut-on utiliser G.711 A-law (PCMA), 8 kHz, mono ? : **G.711 A-law (PCMA)** 

**5.** Quelle est la plage RTP exacte, et quelles IP autoriser dans les deux sens ? : **1024–65535 dans les deux sens** 

**6.** Comment notre application peut-elle recevoir ET renvoyer l'audio en temps réel ? Quelle API est supportée ? : **API REST** 

**7.** Combien d'appels simultanés sont autorisés pour le pilote ? : **30 Appels** 

**8.** Qui configure le routage et le pare-feu, et quand peut-on faire un appel de test ensemble ? : **DSI ARS** 

## **13. Tableau de collecte et livrables** 

_★ = indispensable avant de quitter la réunion._ 

|**Sujet**|**Réponse / valeur**|**Responsable**|**Statut**|
|---|---|---|---|
|★Opérateur télécom et contact technique|À confirmer  :**Ooredoo**|||



ARS Agent IA — Prérequis VoIP / téléphonie — page 4 

|**Sujet**|**Réponse / valeur**|**Responsable**|**Statut**|
|---|---|---|---|
|★Architecture actuelle (PBX / SBC /<br>opérateur)|À confirmer :**IPBX Cisco Call Manager**|||
|★PBX / SBC : marque, modèle, version|À confirmer :**CISCO 12.5**|||
|★DID de test et destination / extension IA|À confirmer :**36200201**|||
|Type de trunk ; registrar / proxy|À confirmer :**Peer**|||
|★SIP : FQDN / IP, port, transport|À confirmer :**22.34.60.1/22.34.60.2**|||
|Authentification SIP|À confirmer:|||
|★Codec négocié, fréquence, ptime|À confirmer :**G711 A**|||
|★Plage RTP/SRTP exacte (SRTP oui/non)|À confirmer :**RTP** **1024–65535 UDP**|||
|★IP sources et destinations à autoriser (IP du<br>site, IP serveur IA)|À confirmer :|||
|VLAN / sous-réseau voix ; règles pare-feu|À confirmer :**22**|||
|★Méthode de streaming média +<br>documentation API|À confirmer :|||
|★Canaux / appels simultanés disponibles|À confirmer :**30 appels**|||
|DTMF ; transfert humain|À confirmer :**rtp-nte humain**|||
|★Responsable réseau / pare-feu|À confirmer:**DSI ARS**|||
|★Créneau et responsable du test|À confirmer|||



**À obtenir ensuite :** identifiants et secrets (canal sécurisé) • certificats et chaîne de confiance (TLS/SRTP) • règles de pare-feu approuvées • documentation API complète • procédure de transfert humain et numéro de secours • procédure d'escalade opérateur. 

## **14. Notes de réunion** 

|**Rubrique**|**À compléter**|
|---|---|
|**Architecture confirmée**||
|**Contact technique**||
|**Paramètres reçus**||
|**Informations manquantes / blocages**||
|**Actions, responsables, échéances**||



ARS Agent IA — Prérequis VoIP / téléphonie — page 5 

