"""Tests for the shared parser; this file is copied together with whatsapp_chat.py."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import whatsapp_chat
from whatsapp_chat import CALL, DELETED, EXCLUDED, MESSAGE, SYSTEM, classify, read_chat

PROJECT = Path(__file__).resolve().parents[1]


class ReadChatTests(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'chat.txt'
            path.write_text(text, encoding='utf-8')
            return read_chat(path)

    def test_header_formats_bom_and_multiline_messages(self):
        chat = self.read(
            '\ufeff[1.10.2026, 10:00] Ayşe: Merhaba\n'
            'ikinci satır\n'
            '[1.10.2026 10:01:05] Bora:\n'
            'boş satırla başlayan mesaj\n'
        )
        self.assertEqual([(r.timestamp, r.sender, r.text) for r in chat.records], [
            (datetime(2026, 10, 1, 10, 0), 'Ayşe', 'Merhaba\nikinci satır'),
            (datetime(2026, 10, 1, 10, 1, 5), 'Bora', '\nboş satırla başlayan mesaj'),
        ])

    def test_timestamp_line_without_sender_ends_the_previous_message(self):
        chat = self.read(
            '[1.10.2026 10:00:00] Ayşe: Merhaba\n'
            '[1.10.2026 10:01:00] Sistem bildirimi\n'
            'bu satır kimseye eklenmemeli\n'
            '[1.10.2026 10:02:00] Bora: Selam\n'
        )
        self.assertEqual([r.text for r in chat.records], ['Merhaba', 'Selam'])

    def test_pasted_older_chat_lines_stay_inside_the_message(self):
        chat = self.read(
            '[27.2.2022 18:38:49] Ayşe: Şu eski konuşmaya bak:\n'
            '[11.9.2018 16:18:00] Can: yıllar önceki mesaj\n'
            '[11.9.2018 16:19:00] Ayşe: buna cevap\n'
            '[27.2.2022 18:40:00] Bora: haha\n'
            # A few hours out of order is a late delivery, not a paste.
            '[27.2.2022 15:00:00] Can: geç gelen mesaj\n'
        )
        self.assertEqual([(r.timestamp, r.sender) for r in chat.records], [
            (datetime(2022, 2, 27, 18, 38, 49), 'Ayşe'),
            (datetime(2022, 2, 27, 18, 40), 'Bora'),
            (datetime(2022, 2, 27, 15, 0), 'Can'),
        ])
        self.assertEqual(chat.records[0].text, 'Şu eski konuşmaya bak:\n'
                         '[11.9.2018 16:18:00] Can: yıllar önceki mesaj\n[11.9.2018 16:19:00] Ayşe: buna cevap')

    def test_excluded_senders_and_their_continuations_are_left_out(self):
        chat = self.read(
            '[1.10.2026 10:00:00] \u200eSiz: Görüntülü arama\n'
            'devam\n'
            '[1.10.2026 10:01:00] \u200fMeta AI\u200e: bot yanıtı\n'
            '[1.10.2026 10:02:00] Meta AI Seven: Merhaba\n'
        )
        # The exporting phone's own calls are kept as calls.
        self.assertEqual([(r.sender, r.text, r.kind) for r in chat.records],
                         [('Siz', 'Görüntülü arama\ndevam', CALL), ('Meta AI Seven', 'Merhaba', MESSAGE)])
        self.assertEqual(self.read('[1.10.2026 10:00:00] Siz: Merhaba\n').records, [])

    def test_exporter_calls_take_the_exporter_name(self):
        # Only the exporter's own deleted messages read "Bu mesajı sildiniz".
        chat = self.read(
            '[1.10.2026 10:00:00] Ayşe: \u200eBu mesaj silindi.\n'
            '[1.10.2026 10:01:00] Bora: \u200eBu mesajı sildiniz.\n'
            '[1.10.2026 10:02:00] \u200eSiz: \u200eSesli arama, 2 dk.\n'
            '[1.10.2026 10:03:00] Bora: Selam\n'
        )
        self.assertEqual([(r.sender, r.kind) for r in chat.records],
                         [('Ayşe', DELETED), ('Bora', DELETED), ('Bora', CALL), ('Bora', MESSAGE)])
        self.assertFalse(chat.is_group_chat)

    def test_names_written_differently_are_one_name(self):
        # A no-break space, a double space or decomposed letters do not make a second person.
        self.assertEqual(whatsapp_chat.clean_sender('\u200eBurak\u00a0Batman '), 'Burak Batman')
        self.assertEqual(whatsapp_chat.clean_sender('Ayşe  Yılmaz'), 'Ayşe Yılmaz')
        self.assertEqual(whatsapp_chat.clean_sender('Ays\u0327e'), 'Ayşe')

    def test_system_senders_are_whole_names(self):
        self.assertEqual(classify('WhatsApp', 'Mesajlar uçtan uca şifrelenir'), SYSTEM)
        self.assertEqual(classify('Grup Bildirimi', 'Ayarlar değişti'), SYSTEM)
        # A person whose name holds such a word is still a person.
        self.assertEqual(classify('Grup Lideri Ali', 'Yarın buluşuyoruz'), MESSAGE)

    def test_name_variants_of_one_person_are_merged(self):
        chat = self.read(
            '[1.10.2026 10:00:00] Eren Kırılmaz: a\n'
            '[1.10.2026 10:01:00] Eren Kırılmaz (Almanya): b\n'
            '[1.10.2026 10:02:00] ~ Eren Kırılmaz: c\n'
            '[1.10.2026 10:03:00] (Ayşe): d\n'
        )
        self.assertEqual([record.sender for record in chat.records],
                         ['Eren Kırılmaz', 'Eren Kırılmaz', 'Eren Kırılmaz', '(Ayşe)'])

    def test_record_kinds(self):
        chat = self.read(
            '[1.10.2026 10:00:00] Ayşe: \u200eBu mesaj silindi.\n'
            '[1.10.2026 10:01:00] Ayşe: \u200eCevapsız sesli arama\n'
            '[1.10.2026 10:02:00] Ayşe: Sesli arama yapalım mı?\n'
            '[1.10.2026 10:03:00] Ayşe: Merhaba <Bu mesaj düzenlendi>\n'
            '[1.10.2026 10:04:00] Ayşe: \u200eANKET:\nNe yiyelim?\n'
            '[1.10.2026 10:05:00] Ayşe: \u200eBora gruba katıldı\n'
            '[1.10.2026 10:06:00] Ayşe: Bora gruba katıldı mı?\n'
        )
        self.assertEqual([r.kind for r in chat.records], [DELETED, CALL, MESSAGE, MESSAGE, MESSAGE, MESSAGE])
        self.assertNotIn('\u200eBora gruba katıldı', [r.text for r in chat.records])

    def test_classify_without_header_marker(self):
        self.assertEqual(classify('💩', '\u200eBu grubu siz oluşturdunuz'), SYSTEM)
        self.assertEqual(classify('Ayşe', 'Bu grubu siz oluşturdunuz'), MESSAGE)
        self.assertEqual(classify('SİZ', 'Merhaba'), EXCLUDED)
        self.assertEqual(classify('Ayşe', '   '), SYSTEM)

    def test_group_detection(self):
        self.assertFalse(self.read(
            '[1.10.2026 10:00:00] Ayşe: Merhaba\n[1.10.2026 10:01:00] Bora: Selam\n'
        ).is_group_chat)
        self.assertTrue(self.read(
            '[1.10.2026 10:00:00] Ayşe: A\n[1.10.2026 10:01:00] Bora: B\n[1.10.2026 10:02:00] Can: C\n'
        ).is_group_chat)
        chat = self.read(
            '[1.10.2026 10:00:00] Aile: \u200e“Aile” grubunu oluşturdunuz\n'
            '[1.10.2026 10:01:00] Aile: Hoş geldiniz\n'
            '[1.10.2026 10:02:00] Ayşe: Merhaba\n'
        )
        self.assertTrue(chat.is_group_chat)
        self.assertEqual([r.sender for r in chat.records], ['Ayşe'])


class SharedCopyTests(unittest.TestCase):
    def test_copies_in_sibling_projects_are_identical(self):
        # Any folder next to this project that carries the shared parser is a copy.
        for other in sorted(PROJECT.parent.iterdir()):
            if other.resolve() == PROJECT or not (other / 'whatsapp_chat.py').is_file():
                continue
            for name in ('whatsapp_chat.py', 'report_style.py', 'tests/test_whatsapp_chat.py'):
                with self.subTest(project=other.name, file=name):
                    self.assertEqual(
                        (PROJECT / name).read_bytes(), (other / name).read_bytes(),
                        'Run tools/sync_shared.sh in the parent folder after editing a shared file.',
                    )


if __name__ == '__main__':
    unittest.main()
