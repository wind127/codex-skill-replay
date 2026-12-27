"""All papers are synthetic, in-memory fixtures. No network or persistent samples."""
import importlib.util
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

script = Path(__file__).resolve().parents[1]/'skills'/'codex-skill-replay'/'assets'/'recipes'/'figure-evidence'/'scripts'/'evidence.py'
spec = importlib.util.spec_from_file_location('figure_evidence', script)
e = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e)


class EvidenceTests(unittest.TestCase):
    def test_index(self):
        doc = '背景\n图1 和 图 2-1\nFigure 3. a\n' + r'\ref{fig:xyz}'
        answer = e.parse(doc.encode(), '.txt', index=True)
        self.assertIn('locations=3 omitted=0', answer)
        self.assertIn('L2 图1 | 图 2-1', answer)
        self.assertIn('L3 Figure 3', answer)
        self.assertIn(r'L4 \ref{fig:xyz}', answer)
        out=e.figure_index(e.numbered('图2 文字\n'*1000),256)
        self.assertLessEqual(len(out), 256)
        self.assertRegex(out, r'omitted=[1-9]')

    def test_chinese(self):
        text = ('# 方法\n先对所有样本进行分层。\n图 1-2 实验方案\n如图 1-2 所示。\n'
                '## 结果\n观察值为 16%。\n图2显示总体趋势。\n## 讨论\n忽略此处。')
        out = e.evidence(text)
        for s in ('[图题] L3 图 1-2', '[引用] L4 如图', '[引用] L7 图2显示',
                  '[方法] L2 先对', '[结果] L6 观察值', 'omitted=0 clipped=0'):
            self.assertIn(s, out)
        self.assertNotIn('忽略此处', out)

    def test_english_tex(self):
        text = (r'\section{Methods}' + '\nProtocol A.\nFigure S1. Example\n'
                'Figure 2 shows an example.\n' + r'\caption{System}\label{fig:sys}'
                + '\n' + r'As in \ref{fig:sys}.' + '\n% ERROR Figure 5')
        out = e.parse(text.encode(), '.tex')
        for s in ('[图题] L3 Figure S1.', '[引用] L4 Figure 2 shows',
                  r'[图题] L5 \caption', r'[引用] L6 As in \ref', '[方法] L2 Protocol'):
            self.assertIn(s, out)
        self.assertNotIn('ERROR', out)

    def test_word_split_run(self):
        xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               '<w:body><w:p/><w:p><w:r><w:t>图</w:t></w:r><w:r><w:t>3 流程</w:t></w:r></w:p>'
               '<w:p><w:r><w:t>见图3。</w:t></w:r></w:p></w:body></w:document>')
        buffer = BytesIO()
        with ZipFile(buffer, 'w') as z:
            z.writestr('word/document.xml', xml.encode())
            z.writestr('word/header1.xml', b'Figure 999. Header')
        out = e.parse(buffer.getvalue(), '.docx')
        self.assertIn('[图题] P2 图3 流程', out)
        self.assertIn('[引用] P3 见图3。', out)
        self.assertNotIn('999', out)

    def test_budget(self):
        text = '很多无关正文。'*200 + '参见图8。\n' + ('图1 标题'+'甲'*600+'\n')*40
        text += '采取实验设计。\n准确率 38%。\n'
        for n in (256, 512, 1000, 4000):
            out = e.evidence(text, n)
            self.assertLessEqual(len(out), n)
            self.assertRegex(out, r'omitted=[1-9]\d* clipped=[1-9]')
            for tag in ('[图题]', '[引用]', '[方法]', '[结果]', '参见图8'):
                self.assertIn(tag, out)

    def test_empty_invalid(self):
        self.assertIn('未展示任何候选', e.evidence('仅有普通文字'))
        with self.assertRaises(ValueError):
            e.evidence('', 32)
        with self.assertRaises(ValueError):
            e.parse(b'\xff', '.md')
        with self.assertRaises(ValueError):
            e.parse(b'Figure 1', '.bin')

    @unittest.skipUnless(importlib.util.find_spec('pypdf'), 'PDF support optional')
    def test_pdf(self):
        from pypdf import PdfWriter
        from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
        pdf = PdfWriter()
        pdf.add_blank_page(width=240, height=240)
        page = pdf.add_blank_page(width=240, height=240)
        font = DictionaryObject({NameObject('/Type'):NameObject('/Font'),
                                 NameObject('/Subtype'):NameObject('/Type1'),
                                 NameObject('/BaseFont'):NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({
            NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
        content = DecodedStreamObject()
        content.set_data(b'BT /F1 12 Tf 15 80 Td (Figure 4. Training curve) Tj ET')
        page[NameObject('/Contents')] = content
        buf = BytesIO()
        pdf.write(buf)
        out = e.parse(buf.getvalue(), '.pdf')
        self.assertIn('[图题] p2 L1 Figure 4', out)
        self.assertIn('空白或无文本页=1', out)

    def test_cli(self):
        cmd = [sys.executable, '-I', '-B', '-X', 'utf8', str(script)]
        run = subprocess.run(cmd + [str(script.parents[1]/'SKILL.md'), '--budget','300'],
                             capture_output=True, timeout=20)
        self.assertEqual(run.returncode, 0)
        self.assertLessEqual(len(run.stdout.decode().rstrip('\n')), 300)
        fail = subprocess.run(cmd + [str(script)], capture_output=True, timeout=20)
        self.assertNotEqual(fail.returncode, 0)

    def test_unc(self):
        with patch.object(sys, 'argv', ['evidence.py', r'\\example.invalid\share\paper.docx']), \
             patch.object(Path, 'is_file', side_effect=AssertionError('remote path touched')), \
             patch.object(sys, 'stderr'), self.assertRaises(SystemExit) as err:
            e.main()
        self.assertEqual(err.exception.code, 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
