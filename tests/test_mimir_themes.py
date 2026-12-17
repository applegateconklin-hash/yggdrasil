import unittest

from tools.mimir_themes import recurrent_topics, same_topic


class JournalThemeDiagnosticsTests(unittest.TestCase):
    def test_changed_title_and_wording_can_repeat_a_subject(self):
        first = "I returned to the ledger's blank columns. Their absence makes the archive feel unfinished."
        second = "The archive ledger has empty spaces; I keep circling what those columns leave unsaid."
        self.assertTrue(same_topic(first, second))
        self.assertEqual(recurrent_topics([first, second]), 1)

    def test_distinct_discovery_and_advancing_project_are_not_automatically_repeats(self):
        ledger = "The archive ledger has blank columns and empty pages."
        garden = "New moss appeared beside the garden pond after rainfall."
        project = "I measured a workbench frame and cut the first lumber piece."
        progress = "I assembled the frame with fasteners and tested its stability."
        self.assertFalse(same_topic(ledger, garden))
        self.assertFalse(same_topic(project, progress))
        self.assertEqual(recurrent_topics([ledger, garden, project, progress]), 0)


if __name__ == "__main__":
    unittest.main()
