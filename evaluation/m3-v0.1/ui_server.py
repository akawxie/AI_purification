from pathlib import Path
from purification.main import create_app
from purification.storage import Store
app=create_app(Store(Path(__file__).parent/'ui.sqlite'))
