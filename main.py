import sys
import sqlite3
import csv
from datetime import datetime, timedelta
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QTextEdit, QComboBox, QDateTimeEdit, QMessageBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QFileDialog, QTabWidget
)
from PyQt6.QtCore import Qt, QTimer, QDateTime
from PyQt6.QtGui import QIcon

STATUS_MAP = {
    'pending': 'Ожидает',
    'completed': 'Выполнено',
}

class Database:
    def __init__(self, db_name="smart_notebook.db"):
        self.conn = sqlite3.connect(db_name, check_same_thread=False)
        self.cursor = self.conn.cursor()
        self._create_tables()

    def _create_tables(self):
        try:
            self.cursor.execute(
                'CREATE TABLE IF NOT EXISTS categories (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL)'
            )
            for name in ['Работа', 'Личные', 'Обучение', 'Здоровье', 'Другое']:
                self.cursor.execute(
                    'INSERT OR IGNORE INTO categories (name) VALUES (?)', (name,)
                )
            self.cursor.execute(
                '''CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT,
                    category_id INTEGER,
                    due_date TEXT,
                    reminder_time TEXT,
                    status TEXT DEFAULT 'pending',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(category_id) REFERENCES categories(id)
                )'''
            )
            self.conn.commit()
        except sqlite3.Error as e:
            print(f"Ошибка при создании таблиц или выполнении SQL: {e}")

    def get_categories(self):
        self.cursor.execute('SELECT * FROM categories ORDER BY id')
        return [dict(id=row[0], name=row[1]) for row in self.cursor.fetchall()]

    def add_category(self, name):
        try:
            self.cursor.execute('INSERT INTO categories (name) VALUES (?)', (name,))
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def delete_category(self, cat_id):
        self.cursor.execute('DELETE FROM categories WHERE id = ?', (cat_id,))
        self.conn.commit()
        return self.cursor.rowcount > 0

    def add_task(self, title, description, category_id, due_date, reminder_time):
        self.cursor.execute(
            'INSERT INTO tasks (title, description, category_id, due_date, reminder_time) VALUES (?, ?, ?, ?, ?)',
            (title, description, category_id, due_date, reminder_time)
        )
        self.conn.commit()
        return self.cursor.lastrowid

    def update_task(self, task_id, **updates):
        if not updates:
            return False
        fields = ', '.join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [task_id]
        self.cursor.execute(f'UPDATE tasks SET {fields} WHERE id = ?', values)
        self.conn.commit()
        return self.cursor.rowcount > 0

    def delete_task(self, task_id):
        self.cursor.execute('DELETE FROM tasks WHERE id = ?', (task_id,))
        self.conn.commit()
        return self.cursor.rowcount > 0

    def get_task(self, task_id):
        self.cursor.execute(
            '''SELECT tasks.id, tasks.title, tasks.description, tasks.category_id, tasks.due_date,
                      tasks.reminder_time, tasks.status, tasks.created_at
               FROM tasks WHERE tasks.id = ?''',
            (task_id,)
        )
        row = self.cursor.fetchone()
        if not row:
            return None
        keys = ['id', 'title', 'description', 'category_id', 'due_date', 'reminder_time', 'status', 'created_at']
        return dict(zip(keys, row))

    def get_all_tasks(self):
        self.cursor.execute(
            '''SELECT tasks.id, tasks.title, tasks.description, tasks.category_id, tasks.due_date,
                      tasks.reminder_time, tasks.status, tasks.created_at
               FROM tasks ORDER BY tasks.id'''
        )
        keys = ['id', 'title', 'description', 'category_id', 'due_date', 'reminder_time', 'status', 'created_at']
        rows = self.cursor.fetchall()
        return [dict(zip(keys, row)) for row in rows]

    def close(self):
        self.conn.close()

class Task:
    def __init__(self, db, id=None, title='', description='', category_id=None,
                 due_date=None, reminder_time=None, status='pending', created_at=None):
        self.db = db
        self.id = id
        self.title = title
        self.description = description
        self.category_id = category_id
        self.due_date = due_date
        self.reminder_time = reminder_time
        self.status = status
        self.created_at = created_at

    def save(self):
        if self.id is None:
            self.id = self.db.add_task(self.title, self.description, self.category_id, self.due_date, self.reminder_time)
            return self.id is not None
        else:
            return self.db.update_task(self.id,
                                       title=self.title,
                                       description=self.description,
                                       category_id=self.category_id,
                                       due_date=self.due_date,
                                       reminder_time=self.reminder_time,
                                       status=self.status)

    def delete(self):
        if self.id is None:
            return False
        result = self.db.delete_task(self.id)
        if result:
            self.id = None
        return result

    @classmethod
    def load(cls, db, task_id):
        data = db.get_task(task_id)
        if data:
            return cls(db, **data)
        return None

class TaskManager:
    def __init__(self, db):
        self.db = db

    def add_task(self, title, description, category_id, due_date, reminder_time):
        task = Task(self.db, title=title, description=description, category_id=category_id,
                    due_date=due_date, reminder_time=reminder_time)
        task.save()
        return task

    def update_task(self, task_id, **kwargs):
        return self.db.update_task(task_id, **kwargs)

    def complete_task(self, task_id):
        return self.db.update_task(task_id, status='completed')

    def delete_task(self, task_id):
        return self.db.delete_task(task_id)

    def get_task(self, task_id):
        return Task.load(self.db, task_id)

    def get_all_tasks(self):
        data = self.db.get_all_tasks()
        tasks = []
        for task in data:
            tasks.append(Task(self.db, **task))
        return tasks

    def get_tasks_by_status(self, status):
        data = [t for t in self.db.get_all_tasks() if t['status'] == status]
        return [Task(self.db, **task) for task in data]

class ReminderManager:
    def __init__(self, task_manager, callback):
        self.task_manager = task_manager
        self.callback = callback
        self.timer = QTimer()
        self.timer.setInterval(15 * 1000)
        self.timer.timeout.connect(self.check_reminders)

    def start(self):
        self.timer.start()

    def stop(self):
        self.timer.stop()

    def check_reminders(self):
        try:
            now = datetime.now()
            tasks_data = self.task_manager.db.get_all_tasks()
            for data in tasks_data:
                if data['status'] == 'pending' and data['reminder_time']:
                    try:
                        reminder_dt = datetime.fromisoformat(data['reminder_time'])
                    except Exception:
                        continue
                    if reminder_dt <= now:
                        task = Task(self.task_manager.db, **data)
                        self.callback(task)
                        self.task_manager.update_task(task.id, reminder_time=None)
        except Exception as e:
            print(f"Ошибка в ReminderManager.check_reminders: {e}")

def export_tasks_to_csv(tasks, filename):
    try:
        with open(filename, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(
                ['ID', 'Title', 'Description', 'CategoryID', 'Due Date', 'Reminder Time', 'Status', 'Created At'])
            for task in tasks:
                writer.writerow([
                    task.id, task.title, task.description, task.category_id,
                    task.due_date or '', task.reminder_time or '', task.status, task.created_at or ''
                ])
    except Exception as e:
        print(f"Ошибка при экспорте задач в CSV: {e}")

def import_tasks_from_csv(db, filename):
    try:
        count = 0
        with open(filename, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                category_id = None
                cat_id_str = row.get('CategoryID', '').strip()
                if cat_id_str.isdigit():
                    cat_id = int(cat_id_str)
                    try:
                        db.cursor.execute('SELECT id FROM categories WHERE id = ?', (cat_id,))
                        res = db.cursor.fetchone()
                        if res:
                            category_id = res[0]
                    except Exception as e:
                        print(f"Ошибка проверки категории при импорте: {e}")
                db.add_task(
                    row['Title'].strip(), row.get('Description', '').strip(), category_id,
                    row.get('Due Date') or None, row.get('Reminder Time') or None
                )
                count += 1
        return count
    except Exception as e:
        print(f"Ошибка при импорте задач из CSV: {e}")
        return 0

class SmartNotebookApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Умный ежедневник")
        self.resize(900, 600)
        self.setWindowIcon(QIcon())
        self.db = Database()
        self.task_manager = TaskManager(self.db)
        self.reminder_manager = ReminderManager(self.task_manager, self.show_reminder)
        self.categories_cache = []
        self.setup_ui()
        self.load_categories()
        self.load_tasks()
        self.load_categories_table()
        self.reminder_manager.start()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        title = QLabel("<h2>Умный ежедневник</h2>")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        self.tab_tasks = QWidget()
        self.tabs.addTab(self.tab_tasks, "Задачи")
        self.tab_categories = QWidget()
        self.tabs.addTab(self.tab_categories, "Категории")
        self.tab_io = QWidget()
        self.tabs.addTab(self.tab_io, "Импорт / Экспорт")

        tasks_layout = QVBoxLayout(self.tab_tasks)
        self.task_table = QTableWidget(0, 6)
        self.task_table.setHorizontalHeaderLabels(
            ["ID", "Название", "Категория", "Срок", "Напоминание", "Статус"])
        self.task_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.task_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.task_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        tasks_layout.addWidget(self.task_table)
        form_layout = QHBoxLayout()
        tasks_layout.addLayout(form_layout)
        form_left = QVBoxLayout()
        form_right = QVBoxLayout()
        form_layout.addLayout(form_left, 3)
        form_layout.addLayout(form_right, 1)
        self.input_title = QLineEdit()
        self.input_title.setPlaceholderText("Название задачи")
        form_left.addWidget(QLabel("Название"))
        form_left.addWidget(self.input_title)
        self.input_category = QComboBox()
        form_left.addWidget(QLabel("Категория"))
        form_left.addWidget(self.input_category)
        self.input_due_date = QDateTimeEdit()
        self.input_due_date.setCalendarPopup(True)
        self.input_due_date.setDisplayFormat("yyyy-MM-dd HH:mm")
        form_left.addWidget(QLabel("Срок (необязательно)"))
        form_left.addWidget(self.input_due_date)
        self.input_reminder = QDateTimeEdit()
        self.input_reminder.setCalendarPopup(True)
        self.input_reminder.setDisplayFormat("yyyy-MM-dd HH:mm")
        form_left.addWidget(QLabel("Напоминание (необязательно)"))
        form_left.addWidget(self.input_reminder)
        self.input_description = QTextEdit()
        self.input_description.setPlaceholderText("Описание")
        form_left.addWidget(QLabel("Описание"))
        form_left.addWidget(self.input_description)
        self.btn_add = QPushButton("Добавить")
        self.btn_update = QPushButton("Обновить")
        self.btn_complete = QPushButton("Выполнено")
        self.btn_delete = QPushButton("Удалить")
        form_right.addWidget(self.btn_add)
        form_right.addWidget(self.btn_update)
        form_right.addWidget(self.btn_complete)
        form_right.addWidget(self.btn_delete)
        form_right.addStretch()
        self.btn_add.clicked.connect(self.add_task)
        self.btn_update.clicked.connect(self.update_task)
        self.btn_complete.clicked.connect(self.complete_task)
        self.btn_delete.clicked.connect(self.delete_task)
        self.task_table.selectionModel().selectionChanged.connect(self.on_task_selected)

        categories_layout = QVBoxLayout(self.tab_categories)
        self.cat_table = QTableWidget(0, 2)
        self.cat_table.setHorizontalHeaderLabels(["ID", "Название"])
        self.cat_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.cat_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        categories_layout.addWidget(self.cat_table)
        cat_controls = QHBoxLayout()
        self.cat_input = QLineEdit()
        self.cat_input.setPlaceholderText("Новая категория")
        self.cat_add_btn = QPushButton("Добавить категорию")
        self.cat_delete_btn = QPushButton("Удалить категорию")
        cat_controls.addWidget(self.cat_input)
        cat_controls.addWidget(self.cat_add_btn)
        cat_controls.addWidget(self.cat_delete_btn)
        categories_layout.addLayout(cat_controls)
        self.cat_add_btn.clicked.connect(self.add_category)
        self.cat_delete_btn.clicked.connect(self.delete_category)

        io_layout = QVBoxLayout(self.tab_io)
        self.import_btn = QPushButton("Импорт из CSV")
        self.export_btn = QPushButton("Экспорт в CSV")
        io_layout.addWidget(self.import_btn)
        io_layout.addWidget(self.export_btn)
        self.import_btn.clicked.connect(self.import_tasks)
        self.export_btn.clicked.connect(self.export_tasks)

        self.input_due_date.setSpecialValueText("(не задано)")
        self.input_due_date.setDateTime(QDateTime())
        self.input_due_date.setMinimumDateTime(QDateTime())

        self.input_reminder.setSpecialValueText("(не задано)")
        self.input_reminder.setDateTime(QDateTime())
        self.input_reminder.setMinimumDateTime(QDateTime())

    def load_tasks(self):
        tasks = self.task_manager.get_all_tasks()
        self.task_table.setRowCount(0)
        for task in tasks:
            self.add_task_to_table(task)

    def add_task_to_table(self, task):
        row = self.task_table.rowCount()
        self.task_table.insertRow(row)
        self.task_table.setItem(row, 0, QTableWidgetItem(str(task.id)))
        self.task_table.setItem(row, 1, QTableWidgetItem(task.title))
        cat_name = next((c['name'] for c in self.categories_cache if c['id'] == task.category_id), '')
        self.task_table.setItem(row, 2, QTableWidgetItem(cat_name))
        self.task_table.setItem(row, 3, QTableWidgetItem(task.due_date or ''))
        self.task_table.setItem(row, 4, QTableWidgetItem(task.reminder_time or ''))
        self.task_table.setItem(row, 5, QTableWidgetItem(STATUS_MAP.get(task.status, task.status)))

    def load_categories(self):
        self.categories_cache = self.db.get_categories()
        self.input_category.clear()
        for cat in self.categories_cache:
            self.input_category.addItem(cat['name'], cat['id'])
        self.load_categories_table()

    def load_categories_table(self):
        cats = self.categories_cache
        self.cat_table.setRowCount(0)
        for cat in cats:
            row = self.cat_table.rowCount()
            self.cat_table.insertRow(row)
            self.cat_table.setItem(row, 0, QTableWidgetItem(str(cat['id'])))
            self.cat_table.setItem(row, 1, QTableWidgetItem(cat['name']))

    def on_task_selected(self, selected, deselected):
        indexes = self.task_table.selectionModel().selectedRows()
        if not indexes:
            self.clear_task_form()
            return
        row = indexes[0].row()
        item = self.task_table.item(row, 0)
        if not item:
            self.clear_task_form()
            return
        task_id = int(item.text())
        task = self.task_manager.get_task(task_id)
        if not task:
            self.clear_task_form()
            return
        self.fill_task_form(task)

    def fill_task_form(self, task):
        self.input_title.setText(task.title or '')
        idx = self.input_category.findData(task.category_id)
        self.input_category.setCurrentIndex(idx if idx >= 0 else 0)
        if task.due_date:
            dt = QDateTime.fromString(task.due_date, Qt.DateFormat.ISODate)
            if dt.isValid():
                self.input_due_date.setDateTime(dt)
            else:
                self.input_due_date.clear()
        else:
            self.input_due_date.clear()
        if task.reminder_time:
            rt = QDateTime.fromString(task.reminder_time, Qt.DateFormat.ISODate)
            if rt.isValid():
                self.input_reminder.setDateTime(rt)
            else:
                self.input_reminder.clear()
        else:
            self.input_reminder.clear()
        self.input_description.setPlainText(task.description or '')

    def clear_task_form(self):
        self.input_title.clear()
        self.input_description.clear()
        self.input_category.setCurrentIndex(0)
        self.input_due_date.clear()
        self.input_reminder.clear()
        self.task_table.clearSelection()

    def add_task(self):
        title = self.input_title.text().strip()
        if not title:
            QMessageBox.warning(self, "Ошибка", "Введите название задачи.")
            return
        category_id = self.input_category.currentData()
        due_date_dt = self.input_due_date.dateTime()
        reminder_dt = self.input_reminder.dateTime()
        due_date_str = None
        reminder_str = None
        now = QDateTime.currentDateTime()
        if due_date_dt.isValid() and due_date_dt > now:
            due_date_str = due_date_dt.toString(Qt.DateFormat.ISODate)
        if reminder_dt.isValid() and reminder_dt > now:
            reminder_str = reminder_dt.toString(Qt.DateFormat.ISODate)
        task = self.task_manager.add_task(title, self.input_description.toPlainText(), category_id, due_date_str,
                                          reminder_str)
        if task.id is not None:
            self.clear_task_form()
            self.load_tasks()
            QMessageBox.information(self, "Успех", f"Задача '{title}' добавлена.")
        else:
            QMessageBox.warning(self, "Ошибка", "Не удалось добавить задачу.")

    def update_task(self):
        indexes = self.task_table.selectionModel().selectedRows()
        if not indexes:
            QMessageBox.warning(self, "Ошибка", "Выберите задачу для обновления.")
            return
        row = indexes[0].row()
        task_id = int(self.task_table.item(row, 0).text())
        title = self.input_title.text().strip()
        if not title:
            QMessageBox.warning(self, "Ошибка", "Введите название задачи.")
            return
        category_id = self.input_category.currentData()
        due_date_dt = self.input_due_date.dateTime()
        reminder_dt = self.input_reminder.dateTime()
        due_date_str = None
        reminder_str = None
        now = QDateTime.currentDateTime()
        if due_date_dt.isValid() and due_date_dt > now:
            due_date_str = due_date_dt.toString(Qt.DateFormat.ISODate)
        if reminder_dt.isValid() and reminder_dt > now:
            reminder_str = reminder_dt.toString(Qt.DateFormat.ISODate)
        success = self.task_manager.update_task(task_id, title=title,
                                                description=self.input_description.toPlainText(),
                                                category_id=category_id,
                                                due_date=due_date_str,
                                                reminder_time=reminder_str,
                                                status='pending')
        if success:
            self.load_tasks()
            self.clear_task_form()
            QMessageBox.information(self, "Успех", "Задача обновлена.")
        else:
            QMessageBox.warning(self, "Ошибка", "Не удалось обновить задачу.")

    def complete_task(self):
        indexes = self.task_table.selectionModel().selectedRows()
        if not indexes:
            QMessageBox.warning(self, "Ошибка", "Выберите задачу для отметки выполненной.")
            return
        row = indexes[0].row()
        task_id = int(self.task_table.item(row, 0).text())
        if self.task_manager.complete_task(task_id):
            self.load_tasks()
            QMessageBox.information(self, "Успех", "Задача отмечена как выполненная.")
        else:
            QMessageBox.warning(self, "Ошибка", "Не удалось обновить статус задачи.")

    def delete_task(self):
        indexes = self.task_table.selectionModel().selectedRows()
        if not indexes:
            QMessageBox.warning(self, "Ошибка", "Выберите задачу для удаления.")
            return
        reply = QMessageBox.question(self, "Подтверждение удаления", "Удалить выбранную задачу?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            row = indexes[0].row()
            task_id = int(self.task_table.item(row, 0).text())
            if self.task_manager.delete_task(task_id):
                self.load_tasks()
                self.clear_task_form()
                QMessageBox.information(self, "Успех", "Задача удалена.")
            else:
                QMessageBox.warning(self, "Ошибка", "Не удалось удалить задачу.")

    def add_category(self):
        name = self.cat_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Ошибка", "Введите название категории.")
            return
        if self.db.add_category(name):
            self.load_categories()
            self.load_categories_table()
            self.cat_input.clear()
            QMessageBox.information(self, "Успех", f"Категория '{name}' добавлена.")
        else:
            QMessageBox.warning(self, "Ошибка", f"Категория '{name}' уже существует.")

    def delete_category(self):
        selected = self.cat_table.selectedItems()
        if not selected:
            QMessageBox.warning(self, "Ошибка", "Выберите категорию для удаления.")
            return
        reply = QMessageBox.question(self, "Подтверждение удаления",
                                     "Удалить выбранную категорию? Задачи с ней останутся без категории.",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            cat_id = int(selected[0].text())
            if self.db.delete_category(cat_id):
                self.load_categories()
                self.load_categories_table()
                QMessageBox.information(self, "Успех", "Категория удалена.")
            else:
                QMessageBox.warning(self, "Ошибка", "Не удалось удалить категорию.")

    def import_tasks(self):
        try:
            path, _ = QFileDialog.getOpenFileName(self, "Импорт из CSV", "", "CSV Files (*.csv)")
            if not path:
                return
            count = 0
            with open(path, 'r', newline='', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    category_id = None
                    cat_id_str = row.get('CategoryID', '').strip()
                    if cat_id_str.isdigit():
                        cat_id = int(cat_id_str)
                        self.db.cursor.execute('SELECT id FROM categories WHERE id = ?', (cat_id,))
                        res = self.db.cursor.fetchone()
                        if res:
                            category_id = res[0]
                    self.db.add_task(
                        row['Title'].strip(), row.get('Description', '').strip(), category_id,
                        row.get('Due Date') or None, row.get('Reminder Time') or None
                    )
                    count += 1
            self.load_tasks()
            QMessageBox.information(self, "Импорт завершён", f"Импортировано задач: {count}")
        except Exception as e:
            QMessageBox.warning(self, "Ошибка", f"Ошибка при импорте: {e}")

    def export_tasks(self):
        try:
            path, _ = QFileDialog.getSaveFileName(self, "Экспорт в CSV", "tasks_export.csv", "CSV Files (*.csv)")
            if not path:
                return
            tasks = self.task_manager.get_all_tasks()
            with open(path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(
                    ['ID', 'Title', 'Description', 'CategoryID', 'Due Date', 'Reminder Time', 'Status', 'Created At'])
                for task in tasks:
                    writer.writerow([
                        task.id, task.title, task.description, task.category_id,
                        task.due_date or '', task.reminder_time or '', task.status, task.created_at or ''
                    ])
            QMessageBox.information(self, "Экспорт завершён", f"Задачи экспортированы в {path}")
        except Exception as e:
            QMessageBox.warning(self, "Ошибка", f"Ошибка при экспорте: {e}")

    def show_reminder(self, task):
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setWindowTitle("Напоминание")
        msg.setText(f"Задача '{task.title}' должна быть выполнена к {task.due_date}")
        msg.exec()

    def closeEvent(self, event):
        reply = QMessageBox.question(self, "Закрыть приложение", "Вы действительно хотите выйти?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self.reminder_manager.stop()
            self.db.close()
            event.accept()
        else:
            event.ignore()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = SmartNotebookApp()
    window.show()
    ret_code = app.exec()
    sys.exit(ret_code)
