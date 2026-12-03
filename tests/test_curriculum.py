import random
import unittest
from fractions import Fraction

import curriculum as curriculum
from data import curriculum_math
from data import curriculum_inquiry


class CurriculumPapers(unittest.TestCase):
    def test_catalog_structure_matches_papers_for_each_seed(self):
        seen=set()
        catalog=curriculum.catalog()
        for stage in catalog["stages"]:
            for grade in stage["grades"]:
                g=grade["grade"]
                for subject in grade["subjects"]:
                    key=(g,subject["id"])
                    self.assertNotIn(key,seen)
                    seen.add(key)
                    for mode,profile in subject["profiles"].items():
                        for seed in [0,21,2**31-1]:
                            with self.subTest(grade=g,subject=subject["id"],mode=mode,seed=seed):
                                paper=curriculum.generate(stage["id"],g,subject["id"],mode,seed)
                                items=[q for section in paper["sections"] for q in section["items"]]
                                self.assertEqual(list(range(1,len(items)+1)),[q["number"] for q in items])
                                self.assertEqual(subject["assessment_type"],paper["assessment_type"])
                                self.assertEqual(profile["total_points"],sum(q["points"] for q in items))
                                self.assertEqual(profile["item_count"],len(items))
                                self.assertEqual(profile["sections"],[dict(title=s["title"],points=sum(q["points"] for q in s["items"]),item_count=len(s["items"])) for s in paper["sections"]])
                                self.assertTrue(all(q["answer"] and q["stem"] and q["rubric"] for q in items))
                                for q in items:
                                    if q["kind"]=="choice":
                                        self.assertEqual(len(q["options"]),len(set(q["options"])))
                                        self.assertIn(q["answer"],"ABCD"[:len(q["options"])])
        self.assertEqual(len(seen),156)
        self.assertNotIn((7,"physics"),seen)
        self.assertNotIn((8,"chemistry"),seen)
        self.assertIn((9,"chemistry"),seen)

    def test_invalid_scope_does_not_generate(self):
        for query in [("middle",1,"math","mock",1),("primary",2,"chemistry","mock",1),
                      ("high",12,"unknown","mock",1),("high",12,"english","mock",-1),
                      ("high",False,"english","mock",1),("high",10,"english","other",1)]:
            with self.assertRaises(ValueError):
                curriculum.generate(*query)

    def test_grade_specific_math_shapes_and_quantity_answers(self):
        for seed in range(30):
            section=curriculum_math.build(8,random.Random(seed),"mock")[0]
            q=section["items"][0]
            drawing=q["stimulus"]
            x,y=int(drawing["width_label"]),int(drawing["height_label"])
            answer=int(q["options"]["ABCD".index(q["answer"])])
            self.assertEqual(answer**2,x**2+y**2)
            paper=curriculum.generate("primary",3,"math","mock",seed)
            self.assertEqual(paper["item_count"],11)
            self.assertEqual([s["points"] for s in paper["sections"]],[12,12,10,16])
            q=paper["sections"][-1]["items"][0]
            diagram=q["stimulus"]
            perimeter=sum(int(diagram[key].split()[0]) for key in ["width_label","height_label"])*2
            self.assertEqual(str(perimeter),q["answer"])

    def test_data_materials_and_solutions_use_identical_observations(self):
        for seed in range(12):
            sections=curriculum_inquiry.build("chemistry",9,random.Random(seed),"mock")
            case=sections[1]
            row=case["stimulus"]["rows"][1]
            salt,water=int(row[1]),int(row[2])
            self.assertEqual(Fraction(salt,salt+water),Fraction(1,5))
            self.assertEqual(sections[-1]["items"][0]["points"],8)
            added=salt*10-(salt+water)
            self.assertIn(f"应加入 {added} g 水",sections[-1]["items"][0]["answer"])
            diagram=curriculum_inquiry.build("information",12,random.Random(seed),"mock")[1]["stimulus"]
            tp,fn=map(int,diagram["rows"][0][1:])
            fp,tn=map(int,diagram["rows"][1][1:])
            self.assertEqual(Fraction(tp,tp+fn),Fraction(4,5))
            self.assertEqual(Fraction(tp+tn,tp+tn+fp+fn),Fraction(7,10))

    def test_seed_is_reproducible_and_changes_math_data(self):
        p=curriculum.generate("high",12,"math","mock",22)
        self.assertEqual(p,curriculum.generate("high",12,"math","mock",22))
        self.assertNotEqual(p["sections"],curriculum.generate("high",12,"math","mock",23)["sections"])


if __name__=="__main__":
    unittest.main()
