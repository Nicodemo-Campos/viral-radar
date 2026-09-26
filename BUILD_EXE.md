# Viral Radar V0.5 — crear ejecutable de Windows

Primero verifica que la GUI funcione:

```powershell
python run_gui.py
```

Después instala PyInstaller:

```powershell
pip install pyinstaller
```

## Recomendado: onedir

```powershell
pyinstaller `
  --noconfirm `
  --clean `
  --windowed `
  --onedir `
  --name ViralRadar `
  --add-data "profiles;profiles" `
  --add-data ".env;." `
  run_gui.py
```

El ejecutable quedará aproximadamente en:

```text
dist\ViralRadar\ViralRadar.exe
```

Para V0.5 conviene validar primero la GUI desde la carpeta del proyecto.
Más adelante podemos mejorar las rutas portables y crear un instalador real.
