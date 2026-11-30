"""
Справочные данные для быстрого автодополнения и классификации деревьев и кустарников.
Загружает списки по умолчанию из dropdown_choices.json с возможностью пользовательской кастомизации.
"""

import json
import shutil
from pathlib import Path
from typing import Dict, List, Optional

from version import get_app_base_dir, get_bundle_dir, get_user_data_dir, is_frozen_app

DEFAULT_DROPDOWN_FILE = get_bundle_dir() / "dropdown_choices.json"


def ru_alpha_sort_key(text: str):
    """Ключ сортировки по русскому алфавиту (без учёта регистра, 'ё' рядом с 'е')."""
    low = str(text or "").strip().lower()
    return (low.replace("ё", "е"), low)


_FALLBACK_DEFAULTS = {
    "species": [
        "Абрикос",
        "Айва",
        "Акация",
        "Акация желтая (Карагана древовидная)",
        "Алыча",
        "Арония (Черноплодная рябина)",
        "Барбарис",
        "Барбарис обыкновенный",
        "Барбарис Тунберга",
        "Берёза",
        "Берёза карельская",
        "Берёза плосколистная",
        "Берёза повислая",
        "Берёза пушистая",
        "Бересклет",
        "Бересклет бородавчатый",
        "Бересклет европейский",
        "Боярышник",
        "Боярышник кроваво-красный",
        "Боярышник обыкновенный",
        "Боярышник сибирский",
        "Бузина",
        "Бузина красная",
        "Бузина черная",
        "Бук",
        "Бук лесной",
        "Вишня",
        "Вишня обыкновенная",
        "Вяз",
        "Вяз гладкий",
        "Вяз мелколистный",
        "Вяз приземистый",
        "Вяз шершавый (ильм)",
        "Граб",
        "Граб обыкновенный",
        "Груша",
        "Груша обыкновенная",
        "Груша уссурийская",
        "Дёрен",
        "Дёрен белый (свидина)",
        "Дерен кроваво-красный",
        "Дёрен сибирский",
        "Дуб",
        "Дуб красный",
        "Дуб монгольский",
        "Дуб черешчатый",
        "Ель",
        "Ель европейская (обыкновенная)",
        "Ель канадская (сизая)",
        "Ель колючая (голубая)",
        "Ель сибирская",
        "Жимолость",
        "Жимолость обыкновенная",
        "Жимолость съедобная",
        "Жимолость татарская",
        "Ива",
        "Ива белая (ветла)",
        "Ива козья",
        "Ива ломкая (ракита)",
        "Ива остролистная (шелюга)",
        "Ива пепельная",
        "Ива плакучая",
        "Ива прутовидная",
        "Ива пятитычинковая",
        "Ива трехтычинковая",
        "Ирга",
        "Ирга колосистая",
        "Ирга круглолистная",
        "Калина",
        "Калина гордовина",
        "Калина обыкновенная",
        "Карагана",
        "Карагана древовидная",
        "Каштан",
        "Каштан конский обыкновенный",
        "Кедр",
        "Кедр сибирский (Сосна кедровая сибирская)",
        "Кизильник",
        "Кизильник блестящий",
        "Кизильник обыкновенный",
        "Клён",
        "Клён Гиннала (приречный)",
        "Клён зеленокорый",
        "Клён ложноплатановый (явор)",
        "Клён остролистный",
        "Клён полевой",
        "Клён серебристый",
        "Клён татарский",
        "Клён ясенелистный (американский)",
        "Крушина",
        "Крушина ломкая",
        "Лапчатка (Курильский чай)",
        "Лещина",
        "Лещина обыкновенная (орешник)",
        "Липа",
        "Липа амурская",
        "Липа крупнолистная",
        "Липа мелколистная (сердцевидная)",
        "Лиственница",
        "Лиственница Гмелина (даурская)",
        "Лиственница европейская",
        "Лиственница сибирская",
        "Лох",
        "Лох серебристый",
        "Лох узколистный",
        "Малина",
        "Малина обыкновенная",
        "Миндаль",
        "Миндаль низкий (бобовник)",
        "Можжевельник",
        "Можжевельник казацкий",
        "Можжевельник обыкновенный",
        "Облепиха",
        "Облепиха крушиновидная",
        "Ольха",
        "Ольха серая",
        "Ольха черная",
        "Орех",
        "Орех грецкий",
        "Орех маньчжурский",
        "Орех серый",
        "Осина",
        "Осина (Тополь дрожащий)",
        "Пихта",
        "Пихта бальзамическая",
        "Пихта белокорая",
        "Пихта сибирская",
        "Пузыреплодник",
        "Пузыреплодник калинолистный",
        "Роза",
        "Роза морщинистая",
        "Рябина",
        "Рябина обыкновенная",
        "Рябинник",
        "Рябинник рябинолистный",
        "Сирень",
        "Сирень венгерская",
        "Сирень обыкновенная",
        "Слива",
        "Слива домашняя",
        "Слива колючая (тёрн)",
        "Смородина",
        "Смородина альпийская",
        "Смородина золотистая",
        "Смородина красная",
        "Смородина черная",
        "Снежноягодник",
        "Снежноягодник белый",
        "Сосна",
        "Сосна Веймутова",
        "Сосна горная",
        "Сосна крымская",
        "Сосна обыкновенная",
        "Сосна сибирская кедровая",
        "Спирея",
        "Спирея берёзолистная",
        "Спирея Вангутта",
        "Спирея дубравколистная",
        "Спирея иволистная",
        "Спирея средняя",
        "Спирея японская",
        "Сумах",
        "Сумах пушистый (оленерогий)",
        "Тис",
        "Тис ягодный",
        "Тополь",
        "Тополь бальзамический",
        "Тополь белый (серебристый)",
        "Тополь Болле (пирамидальный)",
        "Тополь душистый",
        "Тополь канадский",
        "Тополь лавролистный",
        "Тополь Симона (китайский)",
        "Тополь черный (осокорь)",
        "Туя",
        "Туя западная",
        "Форзиция",
        "Черёмуха",
        "Черемуха Маака",
        "Черемуха обыкновенная",
        "Черёмуха виргинская",
        "Черёмуха пенсильванская",
        "Чубушник",
        "Чубушник венечный (жасмин)",
        "Шелковица",
        "Шиповник",
        "Шиповник (Роза морщинистая)",
        "Шиповник морщинистый",
        "Яблоня",
        "Яблоня домашняя",
        "Яблоня лесная",
        "Яблоня ягодная (сибирская)",
        "Ясень",
        "Ясень зеленый",
        "Ясень ланцетный",
        "Ясень маньчжурский",
        "Ясень обыкновенный",
        "Ясень пенсильванский"
    ],
    "status": [
        "Хорошее",
        "Удовлетворительное",
        "Неудовлетворительное",
        "Аварийное",
        "Сухостой (старый)",
        "Сухостой (свежий)",
        "Усыхающее",
        "Искусственный объект (артефакт)",
        "Ложный объект",
        "Удалённое дерево",
        "Иное (уточнить в комментарии)"
    ],
    "life_forms": [
        "Дерево",
        "Кустарник",
        "Антропоген",
        "Газон",
        "Цветник",
        "Растительный массив",
        "Живая изгородь",
        "Вертикальное озеленение"
    ],
    "habitus": [
        "изогнутое",
        "многоствольное",
        "многовершинное",
        "нависает над объектами",
        "наклонное неаварийное",
        "наклонное аварийное (45 град. и более)",
        "развилка",
        "разреженная крона",
        "поросль от комля",
        "поросль от пня",
        "после кронирования",
        "после глубокой обрезки",
        "иное (конкретизировать в примечаниях)"
    ],
    "crown_defects": [
        "водяные побеги",
        "дефолиация",
        "листогрызущие (хвоегрызущие) вредители",
        "мучнистая роса",
        "некроз листьев",
        "облом вершины",
        "облом скелетных ветвей",
        "суховершинность",
        "усыхание скелетных ветвей",
        "усыхание тонких ветвей",
        "иное (конкретизировать в примечаниях)"
    ],
    "stem_defects": [
        "буровая мука",
        "входные и вылетные отверстия стволовых вредителей",
        "дупло",
        "механические повреждения корней",
        "механические повреждения коры",
        "механические повреждения ствола",
        "морозобоина",
        "наплывы",
        "наросты",
        "остолоп",
        "повреждение коры лосем",
        "плодовые тела иных грибов",
        "плодовые тела опенка",
        "плодовые тела трутовиков",
        "сухобочина",
        "сухостой",
        "трещина",
        "чага",
        "иное (конкретизировать в примечаниях)"
    ]
}


def get_user_dropdown_file() -> Path:
    """Возвращает путь к пользовательскому файлу справочников, сохраняющемуся при обновлениях."""
    return get_user_data_dir() / "dropdown_choices.json"


def find_dropdown_choices_file(project_dir: Optional[Path] = None) -> Optional[Path]:
    """Ищет файл dropdown_choices.json в папке проекта, пользовательском каталоге или рядом с программой."""
    if project_dir is not None:
        p_file = Path(project_dir) / "dropdown_choices.json"
        if p_file.exists():
            return p_file
    if is_frozen_app():
        user_file = get_user_dropdown_file()
        if user_file.exists():
            return user_file
        app_file = get_app_base_dir() / "dropdown_choices.json"
        if app_file.exists():
            return app_file
    if DEFAULT_DROPDOWN_FILE.exists():
        return DEFAULT_DROPDOWN_FILE
    return None


def ensure_editable_dropdown_file(project_dir: Optional[Path] = None) -> Path:
    """Возвращает редактируемый путь к dropdown_choices.json (для .exe копирует его в профиль пользователя)."""
    if project_dir is not None:
        p_file = Path(project_dir) / "dropdown_choices.json"
        if p_file.exists():
            return p_file

    if is_frozen_app():
        user_file = get_user_dropdown_file()
        if not user_file.exists():
            user_file.parent.mkdir(parents=True, exist_ok=True)
            app_file = get_app_base_dir() / "dropdown_choices.json"
            src = app_file if app_file.exists() else DEFAULT_DROPDOWN_FILE
            if src.exists():
                shutil.copy2(src, user_file)
            else:
                save_dropdown_choices({k: list(v) for k, v in _FALLBACK_DEFAULTS.items()}, user_file)
        return user_file

    found = find_dropdown_choices_file(project_dir)
    if found is not None:
        return found
    return DEFAULT_DROPDOWN_FILE


# Глобальные разделяемые списки, обновляемые in-place
COMMON_SPECIES: List[str] = []
STATUS_CHOICES: List[str] = []
LIFE_FORMS: List[str] = []
HABITUS_CHOICES: List[str] = []
CROWN_DEFECTS_CHOICES: List[str] = []
STEM_DEFECTS_CHOICES: List[str] = []


def _sync_global_lists(choices: Dict[str, List[str]]):
    """Обновляет глобальные списки in-place, сохраняя ссылки у импортировавших их модулей."""
    if "species" in choices:
        COMMON_SPECIES.clear()
        COMMON_SPECIES.extend(choices["species"])
    if "status" in choices:
        STATUS_CHOICES.clear()
        STATUS_CHOICES.extend(choices["status"])
    if "life_forms" in choices:
        LIFE_FORMS.clear()
        LIFE_FORMS.extend(choices["life_forms"])
    if "habitus" in choices:
        HABITUS_CHOICES.clear()
        HABITUS_CHOICES.extend(choices["habitus"])
    if "crown_defects" in choices:
        CROWN_DEFECTS_CHOICES.clear()
        CROWN_DEFECTS_CHOICES.extend(choices["crown_defects"])
    if "stem_defects" in choices:
        STEM_DEFECTS_CHOICES.clear()
        STEM_DEFECTS_CHOICES.extend(choices["stem_defects"])


def load_dropdown_choices(json_path: Optional[Path] = None, project_dir: Optional[Path] = None) -> Dict[str, List[str]]:
    """
    Загружает справочники для выпадающих списков из JSON файла.
    Если указан project_dir, сначала ищет dropdown_choices.json в проекте.
    Если файл не найден или поврежден, возвращает проверенные дефолтные значения.
    Синхронизирует глобальные списки (COMMON_SPECIES и др.) in-place.
    """
    file_to_load = json_path
    if file_to_load is None and project_dir is not None:
        file_to_load = find_dropdown_choices_file(project_dir)
    if file_to_load is None:
        file_to_load = DEFAULT_DROPDOWN_FILE
    else:
        file_to_load = Path(file_to_load)

    result = {k: list(v) for k, v in _FALLBACK_DEFAULTS.items()}

    if file_to_load.exists():
        try:
            with open(file_to_load, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                for k in result:
                    if k in loaded and isinstance(loaded[k], list):
                        cleaned = []
                        seen = set()
                        for item in loaded[k]:
                            val_str = str(item).strip()
                            if val_str and val_str not in seen:
                                seen.add(val_str)
                                cleaned.append(val_str)
                        if cleaned:
                            result[k] = cleaned
        except Exception:
            pass

    if "species" in result:
        result["species"] = sorted(result["species"], key=ru_alpha_sort_key)

    _sync_global_lists(result)
    return result


def save_dropdown_choices(data: Dict[str, List[str]], json_path: Optional[Path] = None) -> bool:
    """Сохраняет справочники в файл JSON с форматированием UTF-8."""
    target_path = Path(json_path) if json_path is not None else DEFAULT_DROPDOWN_FILE
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with open(target_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


# Первичная инициализация глобальных констант при импорте модуля
load_dropdown_choices()
