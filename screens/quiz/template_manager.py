import json
import os
import uuid


class TemplateManager:
    """Управляет сохраненными шаблонами сегментов для викторины"""

    def __init__(self):
        self.templates = []
        self.templates_dir = 'assets/templates'
        # Переименовываем файлы с префиксом quiz_
        self.templates_file = os.path.join(self.templates_dir, 'templates_quiz.json')
        self.selected_template_file = os.path.join(self.templates_dir, 'selected_template_quiz.json')
        self._ensure_directory()
        self.load_templates()

    def _ensure_directory(self):
        """Создает директорию для шаблонов если её нет"""
        if not os.path.exists(self.templates_dir):
            os.makedirs(self.templates_dir)

    def load_templates(self):
        """Загружает шаблоны из файла"""
        if os.path.exists(self.templates_file):
            try:
                with open(self.templates_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.templates = data.get('templates', [])
                print(f"✅ Загружено {len(self.templates)} шаблонов викторины")
            except Exception as e:
                print(f"❌ Ошибка загрузки шаблонов викторины: {e}")
                self.templates = []
        else:
            # Создаем шаблоны по умолчанию
            print("📋 Файл шаблонов викторины не найден, создаю стандартные")
            self.templates = [
                {
                    'id': 'default_1',
                    'name': 'Цифры 1-8',
                    'sectors': ['1', '2', '3', '4', '5', '6', '7', '8'],
                    'colors': [
                        [1, 0.2, 0.2], [0.2, 0.8, 0.2], [0.2, 0.4, 1],
                        [1, 0.8, 0.2], [1, 0.4, 0.8], [0.2, 0.8, 0.8],
                        [0.8, 0.4, 1], [1, 0.6, 0.2]
                    ]
                },
                {
                    'id': 'default_2',
                    'name': 'Цвета радуги',
                    'sectors': ['Красный', 'Оранжевый', 'Желтый', 'Зеленый', 'Голубой', 'Синий', 'Фиолетовый'],
                    'colors': [
                        [1, 0, 0], [1, 0.5, 0], [1, 1, 0], [0, 1, 0],
                        [0, 0.5, 1], [0, 0, 1], [0.5, 0, 1]
                    ]
                },
                {
                    'id': 'default_3',
                    'name': 'Вопросы',
                    'sectors': ['Вопрос 1', 'Вопрос 2', 'Вопрос 3', 'Вопрос 4', 'Вопрос 5', 'Вопрос 6'],
                    'colors': [
                        [1, 0.2, 0.2], [0.2, 0.8, 0.2], [0.2, 0.4, 1],
                        [1, 0.8, 0.2], [1, 0.4, 0.8], [0.2, 0.8, 0.8]
                    ]
                },
                {
                    'id': 'default_4',
                    'name': 'Страны',
                    'sectors': ['Россия', 'США', 'Китай', 'Индия', 'Бразилия', 'Австралия', 'Египет', 'Франция'],
                    'colors': [
                        [0.2, 0.4, 0.8], [0.8, 0.2, 0.2], [0.8, 0.2, 0.8],
                        [1, 0.6, 0.2], [0.2, 0.8, 0.4], [0.8, 0.8, 0.2],
                        [0.2, 0.6, 0.8], [0.8, 0.4, 0.6]
                    ]
                },
                {
                    'id': 'default_5',
                    'name': 'Спорт',
                    'sectors': ['Футбол', 'Баскетбол', 'Теннис', 'Хоккей', 'Волейбол', 'Бокс', 'Плавание', 'Лыжи'],
                    'colors': [
                        [0.2, 0.6, 0.2], [0.6, 0.2, 0.2], [0.2, 0.2, 0.6],
                        [0.8, 0.6, 0.2], [0.6, 0.2, 0.6], [0.2, 0.6, 0.6],
                        [0.6, 0.4, 0.2], [0.4, 0.2, 0.6]
                    ]
                }
            ]
            self.save_templates()

    def reload_templates(self):
        """Перезагружает шаблоны из файла (обновляет кэш)"""
        if os.path.exists(self.templates_file):
            try:
                with open(self.templates_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.templates = data.get('templates', [])
                print(f"✅ Шаблоны викторины перезагружены: {len(self.templates)}")
                return True
            except Exception as e:
                print(f"❌ Ошибка при перезагрузке шаблонов викторины: {e}")
                return False
        return False

    def save_templates(self):
        """Сохраняет шаблоны в файл"""
        try:
            with open(self.templates_file, 'w', encoding='utf-8') as f:
                json.dump({'templates': self.templates}, f, ensure_ascii=False, indent=2)
            print(f"✅ Шаблоны викторины сохранены в {self.templates_file}")
            return True
        except Exception as e:
            print(f"❌ Ошибка сохранения шаблонов викторины: {e}")
            return False

    def get_templates(self):
        """Возвращает список всех шаблонов"""
        return self.templates

    def get_template(self, template_id):
        """Возвращает шаблон по ID"""
        for template in self.templates:
            if template.get('id') == template_id:
                return template
        return None

    def create_template(self, template_data):
        """
        Создает новый шаблон из словаря с данными
        template_data: dict с полями name, categories
        Возвращает True если успешно, False если шаблон уже существует
        """
        try:
            # Проверяем, существует ли шаблон с таким именем
            for template in self.templates:
                if template.get('name') == template_data.get('name'):
                    print(f"❌ Шаблон с именем '{template_data.get('name')}' уже существует")
                    return False

            # Создаем новый шаблон с UUID
            new_template = {
                'id': str(uuid.uuid4()),
                'name': template_data.get('name', 'Unnamed'),
                'sectors': template_data.get('categories', []),
                'colors': []
            }

            self.templates.append(new_template)
            self.save_templates()
            print(f"✅ Шаблон викторины '{new_template['name']}' создан с ID: {new_template['id']}")
            return True

        except Exception as e:
            print(f"❌ Ошибка при создании шаблона викторины: {e}")
            return False

    def add_template(self, name, sectors, colors):
        """Добавляет новый шаблон"""
        template = {
            'id': str(uuid.uuid4()),
            'name': name,
            'sectors': sectors,
            'colors': colors
        }
        self.templates.append(template)
        self.save_templates()
        return template

    def update_template(self, template_id, name=None, sectors=None, colors=None):
        """Обновляет существующий шаблон"""
        for template in self.templates:
            if template.get('id') == template_id:
                if name is not None:
                    template['name'] = name
                if sectors is not None:
                    template['sectors'] = sectors
                if colors is not None:
                    template['colors'] = colors
                self.save_templates()
                return True
        return False

    def delete_template(self, template_id):
        """Удаляет шаблон"""
        for i, template in enumerate(self.templates):
            if template.get('id') == template_id:
                if len(self.templates) <= 1:
                    return False
                del self.templates[i]
                self.save_templates()
                return True
        return False

    def get_template_names(self):
        """Возвращает список имен шаблонов"""
        return [t.get('name', 'Без названия') for t in self.templates]

    # === МЕТОДЫ ДЛЯ СОХРАНЕНИЯ ВЫБРАННОГО ШАБЛОНА ===

    def save_selected_template(self, template_id):
        """Сохраняет ID выбранного шаблона"""
        print(f"💾 [save_selected_template] file={self.selected_template_file!r}")
        print(f"💾 [save_selected_template] template_id={template_id!r}")
        print(f"💾 [save_selected_template] dir_exists={os.path.exists(self.templates_dir)}")
        try:
            os.makedirs(self.templates_dir, exist_ok=True)
            with open(self.selected_template_file, 'w', encoding='utf-8') as f:
                json.dump({'selected_template_id': template_id}, f, ensure_ascii=False, indent=2)
            print(f"✅ [save_selected_template] сохранено, "
                  f"exists_after={os.path.exists(self.selected_template_file)}")
            return True
        except Exception as e:
            print(f"❌ [save_selected_template] ошибка: {type(e).__name__}: {e}")
            return False

    def load_selected_template(self):
        """Загружает ID выбранного шаблона"""
        print(f"🔍 [load_selected_template] file={self.selected_template_file!r}")
        print(f"🔍 [load_selected_template] exists={os.path.exists(self.selected_template_file)}")
        print(f"🔍 [load_selected_template] cwd={os.getcwd()!r}")
        print(f"🔍 [load_selected_template] templates_count={len(self.templates)}")

        if os.path.exists(self.selected_template_file):
            try:
                with open(self.selected_template_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    template_id = data.get('selected_template_id')
                    print(f"🔍 [load_selected_template] selected_template_id={template_id!r}")
                    if template_id:
                        result = self.get_template(template_id)
                        print(f"🔍 [load_selected_template] get_template({template_id!r}) → "
                              f"{result.get('name') if result else None!r}")
                        return result
            except Exception as e:
                print(f"❌ Ошибка при загрузке выбранного шаблона викторины: {e}")
                pass

        # Если нет сохраненного шаблона, возвращаем первый по умолчанию
        if self.templates:
            print(f"🔍 [load_selected_template] fallback → templates[0] = "
                  f"{self.templates[0].get('name')!r}")
            return self.templates[0]
        return None

    def get_selected_template_id(self):
        """Возвращает ID выбранного шаблона"""
        if os.path.exists(self.selected_template_file):
            try:
                with open(self.selected_template_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    template_id = data.get('selected_template_id')
                    print(f"🔍 [get_selected_template_id] ID: {template_id}")
                    return template_id
            except Exception as e:
                print(f"❌ Ошибка при загрузке ID выбранного шаблона викторины: {e}")
                return None
        return None

    def clear_selected_template(self):
        """Очищает сохраненный шаблон"""
        if os.path.exists(self.selected_template_file):
            try:
                os.remove(self.selected_template_file)
                print("🗑️ Выбранный шаблон викторины очищен")
                return True
            except Exception as e:
                print(f"❌ Ошибка при очистке выбранного шаблона викторины: {e}")
                pass
        return False