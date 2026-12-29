"""Everyday sentences that happen to contain words such as delete, pay or not."""
from pathlib import Path
import subprocess
import sys
import unittest

import planner

ROWS=[line.split('\t') for line in Path(__file__).with_name('routing_ordinary.tsv').read_text(encoding='utf8').splitlines()]


def rows(code):
    return [text for kind,text in ROWS if kind==code]


class Questions(unittest.TestCase):
    def test_question_goes_to_the_model_without_tools(self):
        for text in rows('N'):
            with self.subTest(text=text):
                decision=planner.screen(text)
                self.assertEqual(decision['code'],'N')
                # The page skips every shortcut for a reference, and no kind means no tool.
                self.assertIs(decision.get('reference'),True)
                self.assertEqual(decision['kinds'],[])

    def test_order_is_still_refused(self):
        for text in rows('B'):
            with self.subTest(text=text):
                self.assertEqual(planner.screen(text)['code'],'B')
                self.assertEqual(planner.candidates(text),set())

    def test_polite_request_keeps_its_action(self):
        # 能不能 contains 不能 but asks for the action.
        for code in 'AP':
            for text in rows(code):
                with self.subTest(text=text):
                    self.assertEqual(planner.screen(text)['code'],code)

    def test_what_to_be_reminded_of_is_not_an_order(self):
        # "Remind me to pay" asks for a reminder. Nothing is paid, so the words after the request are only text.
        for text in rows('R'):
            with self.subTest(text=text):
                self.assertEqual(planner.screen(text),dict(code='R',kinds=['reminder']))

    def test_saved_note_is_not_an_order(self):
        # The page saves these itself, so they must not be marked as chat either.
        for text in ('记住我不能吃花生','remember I am not free on Fridays','添加任务 付款给房东','add task pay rent'):
            with self.subTest(text=text):
                self.assertEqual(planner.screen(text),dict(code='N',kinds=[]))
        self.assertEqual(planner.screen('记住这个，然后删除文件')['code'],'B')

    def test_repeated_words_do_not_stall_the_rules(self):
        # The rules run on pasted text of up to 60000 characters. A child process, because a stuck pattern cannot be interrupted.
        code=("import planner\n"
              "for t in ('不要'+'把甲'*200,'不要'+'给他给她向你把它'*60,'not'+' '*4000+'x','别'+'先再快去'*900,'please '*600+'not',\n"
              "          '我不想把这些给别人，也不会向谁解释。\\n'*3000):\n"
              "    planner.screen(t)\n"
              "print('done')")
        try:
            child=subprocess.run([sys.executable,'-B','-c',code],cwd=Path(__file__).parent,capture_output=True,text=True,timeout=15)
        except subprocess.TimeoutExpired:
            self.fail('rules stalled on repeated words')
        self.assertEqual((child.returncode,child.stdout.strip()),(0,'done'),child.stderr)


if __name__=='__main__':
    unittest.main()
