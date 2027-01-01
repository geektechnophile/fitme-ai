# Measurements

What every number in `measurements.json` means, how to take it on a person, and how far to trust it.

Lengths are in centimetres and weight is in kilograms. Measure barefoot in close-fitting clothes, with the tape snug but not tight.

## What to type in

Sex, age and height are required. Weight, chest, waist and hip make the biggest difference after that. Anything left out is estimated.

| Name | How to take it on a person |
| --- | --- |
| `height` | Floor to the top of the head, back against a wall |
| `weight` | On a scale |
| `neck` | Around the neck, just below the Adam's apple |
| `shoulder_width` | Tape pulled tight across the back, from the bony tip of one shoulder to the other |
| `chest` | Around the fullest part of the chest or bust, tape level, arms down |
| `underbust` | Around the ribs, directly below the bust |
| `waist` | Around the natural waist, two or three centimetres above the navel |
| `hip` | Around the fullest part of the seat |
| `back_length` | From the bone at the base of the neck, down the back to the waist |
| `sleeve` | From the shoulder tip to the wrist bone, arm hanging down |
| `upper_arm` | Around the thickest part of the relaxed upper arm |
| `wrist` | Around the wrist |
| `inseam` | Crotch **to the floor**. Many trouser charts stop at the ankle, so check |
| `thigh` | Around the leg, just below the crotch |
| `calf` | Around the fullest part of the calf |

`measurements.json` also gives `outseam` (waist to floor), `knee` and `ankle`. These can't be typed in.

A tape bridges hollows, so every girth on the avatar is the length of a tight loop around the body at that level, not of its exact outline.

## What happens to wrong numbers

- **Impossible for that height** (inches typed as centimetres, for example): refused, with the range that was expected.
- **Unusual height for a child's age** (160 cm at age 5): the avatar is made, with a note asking to check both.
- **Two numbers hardly ever found on one person** (chest 110 and waist 60): the avatar is made, with a note asking to check both.
- **Numbers that can't all be true on one body** (90 kg with an 88/70/96 figure): the avatar is made as close as possible, `match.ok` is `false`, and a note says which numbers are off.
- **One wrong number that still looks normal** (chest 96 typed as 90): can't be noticed. Asking for weight helps, because it has to agree with the sizes.

## How accurate it is

**Numbers that are typed in** are matched. With ten sizes and the weight typed in for each of 80 real people, the largest miss was 0.3 cm and 0.5 kg.

**Numbers that are estimated** are less certain. For the same 80 people, only height, weight, chest, waist and hip were typed in, and the rest was compared with what had been measured on the person:

| Estimated | Average error, women (cm) | Average error, men (cm) |
| --- | --- | --- |
| Neck | 1.3 | 1.3 |
| Shoulders, bone to bone | 1.2 | 1.7 |
| Back length | 1.3 | 1.7 |
| Sleeve | 1.7 | 2.1 |
| Wrist | 1.0 | 1.1 |
| Inside leg | 2.1 | 2.0 |
| Thigh | 1.6 | 1.9 |
| Calf | 1.5 | 1.7 |
| Ankle | 0.8 | 0.9 |

73% of these estimates were within 2 cm of the person and 88% within 3 cm. The worst was 6.3 cm off. If a garment depends on a measurement, type it in.

The 80 people are 40 women and 40 men aged 18 to 57, drawn at random from the ANSUR II survey. It takes the waist at the navel, so the estimates were made from a waist at that height too. Underbust, upper arm, knee and outseam couldn't be compared, because the survey takes them differently or not at all. `server/tools/check_people.py` repeats the test.

**Children.** A child is not a small adult, so typical head size, weight, chest, waist and hip by age are built in. With only the height typed in, avatars from 3 months to 12 years come within 0.1 cm and 1.1 kg of the published averages. That shows the averages are built in correctly. No real child has been compared.

The averages themselves are less certain for waists. Ours are 3 to 4 cm bigger than in [one Indian study](https://gozi.in/blogs/news/size-chart-for-kids-by-age-and-height) at 3 to 5 years, and about 3 cm smaller than at [one school in Chennai](https://www.ijpediatrics.com/index.php/ijcp/article/download/5728/3546/24870) at 9 years. For a child, always type in the waist.

**The file.** Every `.glb` is opened again after export and measured by separate code. The build fails if anything is more than 0.3 cm off.

## Known limits

- The survey measured US soldiers. Older people and Indian adults have not been compared, and proportions differ between populations.
- The file keeps four bones per point, all that phone viewers support, while the body itself uses up to nine. In mid-step a few points on the shoulder blades sit up to 1 cm from where they should be. Videos are made from the exact body in `body.npz`, so they aren't affected.
- Weight assumes a density of 1.0 kg per litre for everyone.
- Measuring people from video comes later, in Sprint 7, with its own accuracy test.

## Sources

| Used for | Source |
| --- | --- |
| Average adult proportions, and the test above | ANSUR II, the US Army survey of 6,068 adults: [data](https://github.com/hkair/anthropometric-stats/tree/master/data/ansur) and [measuring handbook](https://mreed.umtri.umich.edu/Anthro/ANSUR%20II%20Measurement%20Definitions.pdf) |
| Children's height, weight and head size to age 5 | [WHO child growth standards](https://www.who.int/tools/child-growth-standards/standards) |
| Children's height and weight from age 5 | [Indian Academy of Pediatrics 2015 charts](https://pmc.ncbi.nlm.nih.gov/articles/PMC4481652/), values as listed [here](https://thecarely.com/blog/height-and-weight-chart-for-indian-children/) |
| Children's head size from age 5 | A straight line from the WHO value to the survey's adult average |
| Children's chest, waist and hip | A [children's clothing chart](https://minoti.com/en-de/blogs/news/kids-clothing-size-chart-height-and-age). Not a medical source |
| Body shapes | [Anny](https://github.com/naver/anny) (Apache-2.0 code, CC0 shapes) |

Average proportions were tuned on 80 people from the survey. The accuracy test used a second random draw of 80, two of whom were also in the first.
