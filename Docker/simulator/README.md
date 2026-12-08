# Lapin virtuel sur Mac Apple Silicon

Depuis un clone complet du fork, ouvrir `Docker/simulator/Lapin-graphique.command` avec Docker Desktop démarré et Python 3.12 avec Tk installé dans `/usr/local/bin`. Le lanceur prépare PyNab v1.0.2 et récupère l’adaptateur de démonstration Enki v1.0.1 (Apache 2.0). Le rendu utilise le flux local NabIOVirtual sur le port 10544. Le banc utilise également le port local 18000 pour NabWeb. Libérer ces ports avant de démarrer un deuxième banc.

Les oreilles passent de l’ivoire vers l’avant au gris ardoise vers l’arrière. Le bouton rejoue les trois répétitions calibrées de la vue de face. La profondeur reste estimée.

Pour arrêter le banc depuis ce dossier, exécuter `docker --context desktop-linux compose -p pynab-ear-simulator down`.
