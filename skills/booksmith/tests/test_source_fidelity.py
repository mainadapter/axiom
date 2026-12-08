import tempfile
import unittest
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase.pdfmetrics import stringWidth

from book_epub.extract import extract
from book_epub.validate import audit_editorial


class SourceFidelityTests(unittest.TestCase):
    def document(self, draw):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'source.pdf'
            canvas = Canvas(str(path), pagesize=(600, 800), invariant=1)
            draw(canvas)
            canvas.save()
            return extract(path)

    def test_folios_lists_and_author_notes_share_the_page(self):
        def draw(canvas):
            for page in range(1, 6):
                canvas.drawString(50, 650, '1. A numbered observation.')
                canvas.drawString(50, 620, 'An observation with a reference1.')
                canvas.drawString(50, 155, '1 An author note.')
                canvas.drawRightString(530, 76, str(page) if page != 4 else '19')
                canvas.showPage()
        model = self.document(draw)
        self.assertEqual([t['original'] for t in model['transformations']
                          if t['kind'] == 'exclude_running_matter'], ['1', '2', '3', '5'])
        text = ' '.join(b['text'] for b in model['blocks'])
        for phrase in ['1. A numbered observation.', 'reference1.', '1 An author note.']:
            self.assertEqual(text.count(phrase), 5)
        self.assertIn('19', text)
        self.assertTrue(any(f['code'] == 'unresolved_pagination' and
                            f['evidence']['source'].startswith('p4-') for f in model['findings']))

    def test_uncorroborated_marginal_number_is_retained(self):
        def draw(canvas):
            canvas.drawString(50, 620, 'A numbered fragment follows.')
            canvas.drawString(50, 76, '1')
        model = self.document(draw)
        self.assertFalse(any(l.get('excluded') for l in model['lines']))
        self.assertTrue(any(f['code'] == 'unresolved_pagination' for f in model['findings']))

    def test_tracking_preserves_literal_and_positioned_word_breaks(self):
        def draw(canvas):
            text = canvas.beginText(40, 650)
            text.setFont('Helvetica', 12)
            text.setCharSpace(3)
            text.textOut('Silver bells')
            canvas.drawText(text)
            x = 40 + stringWidth('Silver bells', 'Helvetica', 12) + 3 * len('Silver bells') + 7
            canvas.drawString(x, 650, 'ring', charSpace=3)
        self.assertEqual(self.document(draw)['lines'][0]['text'], 'Silver bells ring')

    def test_contents_checks_order_wrapping_and_short_labels(self):
        def draw(canvas):
            canvas.drawString(50, 700, 'Contents')
            canvas.drawString(50, 650, '1.The distant')
            canvas.drawString(50, 632, 'shore')
            canvas.drawString(50, 610, '2. Return')
            canvas.showPage()
            for title in ['1. The distant shore', '2. Return by sea']:
                canvas.setFont('Times-Bold', 22)
                canvas.drawString(50, 700, title)
                canvas.setFont('Times-Roman', 12)
                canvas.drawString(50, 620, 'A paragraph of ordinary narrative follows.')
                canvas.showPage()
        model = self.document(draw)
        model.update(schema=2, metadata={'title': 'Voyage', 'language': 'en'})
        targets = [b for b in model['blocks'] if b['source'][0] in ('p2-l1', 'p3-l1')]
        for block in targets:
            block.update(kind='heading', level=1)
        def missing():
            return [f['evidence']['label'] for f in audit_editorial(model)
                    if f['evidence'].get('reason') == 'contents_navigation_gap']
        self.assertEqual(missing(), [])
        targets[0].update(kind='paragraph')
        self.assertEqual(missing(), ['1. The distant shore'])
