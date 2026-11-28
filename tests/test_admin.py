from chiron.collectors.university import candidates
from chiron.skill_registry import read_registry

from .support import WorkspaceTest


class AdminTests(WorkspaceTest):
    def test_csv_registry_distinguishes_institutions_and_missing_homepages(self):
        path = self.location / "schools.csv"
        path.write_text(
            "학교명,홈페이지주소,본분교구분명,학교구분명,시도명\n"
            "합성대학교,public.example.org,본교,대학교,서울\n"
            "합성대학교,public.example.org,본교,대학교,서울\n"
            "합성대학교,other.example.org,분교,대학교,인천\n"
            "두번째대학교,,본교,대학교,인천\n",
            encoding="utf-8-sig",
        )
        output = candidates(path)
        self.assertEqual(output["distinct_candidates"], 1)
        self.assertEqual(output["candidates"][0]["status"], "CANDIDATE")
        self.assertEqual(len(output["unconfirmed_homepages"]), 1)

    def test_invalid_registry_cannot_activate(self):
        path = self.location / "skills.json"
        path.write_text('[{"name":"malformed","state":"active"}]', encoding="utf-8")
        with self.assertRaises(ValueError):
            read_registry(path)
