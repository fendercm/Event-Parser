# apps/parser/parsers/__init__.py

from .ra_parser import RAParser
from .allevents_parser import AllEventsParser
from .jambase_parser import JamBaseParser

# Правильный формат: список кортежей (имя, класс)
PARSERS = [
    ('RAParser', RAParser),
    ('AllEventsParser', AllEventsParser),
    ('JamBaseParser', JamBaseParser),
]

# Экспорт для удобного импорта
__all__ = ['RAParser', 'AllEventsParser', 'JamBaseParser', 'PARSERS']