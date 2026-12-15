import unittest

from app.vision.detector import PERSON_TYPE, WEAPON_TYPE
from app.vision.rfdetr_detector import (
    DEFAULT_CLASS_MAP,
    PRETRAINED_CLASS_MAP,
    select_class_map,
)


class ClassMapSelectionTests(unittest.TestCase):
    def test_pretrained_base_detects_person_only(self) -> None:
        class_map = select_class_map(checkpoint=None)
        self.assertEqual(class_map, PRETRAINED_CLASS_MAP)
        self.assertEqual(class_map.get(0), PERSON_TYPE)
        self.assertNotIn(1, class_map)

    def test_checkpoint_detects_person_and_weapon(self) -> None:
        class_map = select_class_map(checkpoint="models/weapon_rfdetr.pt")
        self.assertEqual(class_map, DEFAULT_CLASS_MAP)
        self.assertEqual(class_map.get(0), PERSON_TYPE)
        self.assertEqual(class_map.get(1), WEAPON_TYPE)

    def test_explicit_class_map_wins(self) -> None:
        custom = {7: PERSON_TYPE}
        self.assertEqual(select_class_map(checkpoint=None, class_map=custom), custom)
        self.assertEqual(select_class_map(checkpoint="x.pt", class_map=custom), custom)


if __name__ == "__main__":
    unittest.main()
