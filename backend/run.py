from gc_backend import create_app


app = create_app()

if __name__ == '__main__':
    # use_reloader=False — critique, pas cosmétique : le reloader démarre
    # l'application dans DEUX processus (le surveillant et le serveur), donc
    # deux schedulers de synchro d'activité. Les deux synchronisent la même
    # fenêtre en même temps et se marchent dessus sur la clé unique des logs
    # (erreurs 500). app.py fait déjà de même. Le reloader n'apporte rien ici :
    # ce backend est lancé en sous-processus par le frontend, pas en dev watch.
    app.run(host='127.0.0.1', port=8000, debug=True, use_reloader=False)


