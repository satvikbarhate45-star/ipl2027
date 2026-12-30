"""
Management command to seed 100 top IPL players across all 4 roles:
BAT (30), WK (16), AR (24), BOWL (30).
Idempotent: updates existing records by name so it is safe to run on every Render deploy.
"""
from decimal import Decimal
from django.core.management.base import BaseCommand
from auction.models import Player

# Tuple format: (rank, name, role, country, is_overseas, prev_team, star, bat, bowl, projected_cr, stats)
PLAYERS_DATA = [
    # --- MARQUEE & TOP BATTERS (30) ---
    (1, "Virat Kohli", "BAT", "India", False, "RCB", 96, 97, 18, 22.00, "IPL Legend | 8000+ Runs | SR 132+"),
    (2, "Rohit Sharma", "BAT", "India", False, "MI", 92, 93, 15, 16.50, "5x Title Captain | Powerplay Force"),
    (3, "Suryakumar Yadav", "BAT", "India", False, "MI", 95, 96, 12, 19.50, "360° Striker | SR 145+"),
    (4, "Shubman Gill", "BAT", "India", False, "GT", 92, 93, 12, 17.00, "Orange Cap Winner | Anchor + Surge"),
    (5, "Yashasvi Jaiswal", "BAT", "India", False, "RR", 93, 94, 15, 18.00, "Explosive Opener | SR 150+"),
    (6, "Travis Head", "BAT", "Australia", True, "SRH", 93, 95, 38, 17.50, "Fearless Opener | SR 175+"),
    (7, "Abhishek Sharma", "BAT", "India", False, "SRH", 90, 91, 52, 14.50, "Powerplay Six-Hitter | SR 170+"),
    (8, "Ruturaj Gaikwad", "BAT", "India", False, "CSK", 90, 91, 10, 15.50, "Stylish Opener | Consistent 500+"),
    (9, "Rinku Singh", "BAT", "India", False, "KKR", 89, 90, 14, 13.50, "Clutch Finisher | Ice-Cold Chase"),
    (10, "Shreyas Iyer", "BAT", "India", False, "PBKS", 89, 90, 12, 16.00, "Title-Winning Skipper | Spin Basher"),
    (11, "Tilak Varma", "BAT", "India", False, "MI", 88, 89, 32, 13.00, "Middle-Order Left-Hander | Composed"),
    (12, "Rajat Patidar", "BAT", "India", False, "RCB", 87, 88, 10, 11.50, "Spin Destroyer | Strike Rate 160+"),
    (13, "Sai Sudharsan", "BAT", "India", False, "GT", 88, 89, 12, 12.50, "Run Machine | Avg 47+"),
    (14, "Shivam Dube", "BAT", "India", False, "CSK", 86, 88, 46, 11.00, "Six-Hitting Enforcer vs Spin"),
    (15, "Harry Brook", "BAT", "England", True, "DC", 84, 86, 20, 8.50, "Clean Ball-Striker | High Ceiling"),
    (16, "Dewald Brevis", "BAT", "South Africa", True, "CSK", 82, 84, 34, 7.00, "Young Dynamic Power Hitter"),
    (17, "David Miller", "BAT", "South Africa", True, "LSG", 85, 87, 10, 9.00, "Proven IPL Death-Overs Finisher"),
    (18, "Shimron Hetmyer", "BAT", "West Indies", True, "RR", 84, 86, 10, 9.50, "Explosive Left-Hand Finisher"),
    (19, "Jake Fraser-McGurk", "BAT", "Australia", True, "DC", 83, 85, 10, 8.00, "All-Out Powerplay Aggressor"),
    (20, "Tristan Stubbs", "BAT", "South Africa", True, "DC", 87, 88, 36, 11.50, "Dynamic Finisher | SR 175+"),
    (21, "Tim David", "BAT", "Australia", True, "RCB", 84, 86, 22, 8.50, "Towering Six-Hitter at Death"),
    (22, "Rovman Powell", "BAT", "West Indies", True, "KKR", 80, 82, 28, 5.50, "Powerful Back-End Striker"),
    (23, "Aiden Markram", "BAT", "South Africa", True, "LSG", 83, 84, 48, 7.00, "Calm Middle-Order Captain Option"),
    (24, "Devon Conway", "BAT", "New Zealand", True, "CSK", 83, 84, 10, 6.50, "Classical Left-Handed Opener"),
    (25, "Faf du Plessis", "BAT", "South Africa", True, "DC", 82, 83, 12, 5.00, "Veteran Opener | Elite Fielder"),
    (26, "Devdutt Padikkal", "BAT", "India", False, "RCB", 79, 81, 10, 4.50, "Tall Left-Handed Top-Order Bat"),
    (27, "Angkrish Raghuvanshi", "BAT", "India", False, "KKR", 80, 82, 18, 5.50, "Breakout Indian Top-Order Talent"),
    (28, "Nehal Wadhera", "BAT", "India", False, "PBKS", 79, 81, 24, 4.50, "Crisp Left-Hand Middle-Order Bat"),
    (29, "Ashutosh Sharma", "BAT", "India", False, "DC", 80, 82, 18, 5.50, "Fearless Finisher | 360° Power"),
    (30, "Shashank Singh", "BAT", "India", False, "PBKS", 81, 83, 28, 6.00, "Reliable High-SR Finisher"),

    # --- WICKETKEEPERS (16) ---
    (31, "Rishabh Pant", "WK", "India", False, "LSG", 93, 94, 10, 19.50, "Match-Winning Keeper-Captain"),
    (32, "KL Rahul", "WK", "India", False, "DC", 90, 91, 10, 15.00, "4000+ Runs | Versatile Anchor"),
    (33, "Jos Buttler", "WK", "England", True, "GT", 93, 95, 10, 17.50, "Orange Cap Icon | 7 IPL Hundreds"),
    (34, "Sanju Samson", "WK", "India", False, "RR", 91, 92, 10, 16.50, "Stylish Keeper-Captain | SR 140+"),
    (35, "Heinrich Klaasen", "WK", "South Africa", True, "SRH", 94, 96, 10, 19.00, "World's Best Spin Hitter | SR 175+"),
    (36, "Nicholas Pooran", "WK", "West Indies", True, "LSG", 92, 94, 10, 18.00, "Brutal Power-Hitter | SR 168+"),
    (37, "Ishan Kishan", "WK", "India", False, "SRH", 86, 88, 10, 11.50, "Aggressive Left-Hand Opener-WK"),
    (38, "Phil Salt", "WK", "England", True, "RCB", 88, 90, 10, 12.50, "Explosive Powerplay Blitzkrieg"),
    (39, "Quinton de Kock", "WK", "South Africa", True, "KKR", 85, 86, 10, 8.00, "Proven Left-Hand Keeper-Opener"),
    (40, "Dhruv Jurel", "WK", "India", False, "RR", 83, 84, 10, 8.50, "Composure Under Pressure | Safe Gloves"),
    (41, "Jitesh Sharma", "WK", "India", False, "RCB", 82, 84, 10, 7.50, "Dynamic Death-Overs Keeper"),
    (42, "Prabhsimran Singh", "WK", "India", False, "PBKS", 82, 84, 10, 6.50, "Aggressive Indian Opener-WK"),
    (43, "Ryan Rickelton", "WK", "South Africa", True, "MI", 81, 83, 10, 5.50, "Crisp South African Top-Order WK"),
    (44, "Josh Inglis", "WK", "Australia", True, "PBKS", 82, 84, 10, 6.00, "Smart 360° Australian Keeper"),
    (45, "Rahmanullah Gurbaz", "WK", "Afghanistan", True, "KKR", 79, 81, 10, 4.00, "Fearless Powerplay Striker-WK"),
    (46, "Anuj Rawat", "WK", "India", False, "GT", 76, 78, 10, 3.00, "Solid Backup Indian Keeper-Bat"),

    # --- ALL-ROUNDERS (24) ---
    (47, "Hardik Pandya", "AR", "India", False, "MI", 95, 91, 86, 20.00, "Premier Fast-Bowling All-Rounder"),
    (48, "Ravindra Jadeja", "AR", "India", False, "CSK", 92, 82, 89, 15.50, "3D Superstar | Economy + Gun Fielder"),
    (49, "Sunil Narine", "AR", "West Indies", True, "KKR", 93, 84, 93, 16.50, "Mystery Spin + Pinch-Hitting MVP"),
    (50, "Andre Russell", "AR", "West Indies", True, "KKR", 91, 93, 78, 14.50, "Unstoppable Power + Death Overs"),
    (51, "Axar Patel", "AR", "India", False, "DC", 91, 82, 90, 16.00, "Elite Control + Clutch Batting"),
    (52, "Pat Cummins", "AR", "Australia", True, "SRH", 91, 68, 92, 16.50, "Ice-Cool Leader | Seam Variations"),
    (53, "Glenn Maxwell", "AR", "Australia", True, "PBKS", 87, 89, 68, 10.50, "X-Factor Showman | Handy Off-Spin"),
    (54, "Cameron Green", "AR", "Australia", True, "RCB", 88, 86, 79, 12.50, "Tall Pace All-Rounder | Century Maker"),
    (55, "Liam Livingstone", "AR", "England", True, "RCB", 86, 88, 70, 9.50, "Monster Sixes + Both-Way Spin"),
    (56, "Mitchell Marsh", "AR", "Australia", True, "LSG", 86, 87, 74, 9.50, "Aggressive Top-Order Pace AR"),
    (57, "Marcus Stoinis", "AR", "Australia", True, "PBKS", 86, 86, 72, 10.00, "Big-Game All-Rounder | Finisher"),
    (58, "Sam Curran", "AR", "England", True, "CSK", 85, 76, 84, 9.00, "Left-Arm Swing + Smart Bat"),
    (59, "Washington Sundar", "AR", "India", False, "GT", 84, 72, 83, 8.50, "Powerplay Spin + Left-Hand Bat"),
    (60, "Venkatesh Iyer", "AR", "India", False, "KKR", 86, 87, 64, 12.00, "Playoff Specialist | Clean Striker"),
    (61, "Nitish Kumar Reddy", "AR", "India", False, "SRH", 87, 84, 78, 12.50, "Rising Pace All-Rounder Star"),
    (62, "Riyan Parag", "AR", "India", False, "RR", 87, 86, 68, 12.00, "Explosive No.4 + Leg-Spin Option"),
    (63, "Krunal Pandya", "AR", "India", False, "RCB", 83, 74, 83, 7.50, "Street-Smart Left-Arm Spin AR"),
    (64, "Marco Jansen", "AR", "South Africa", True, "PBKS", 85, 70, 86, 9.50, "Bounce + Left-Arm Powerplay Swing"),
    (65, "Rachin Ravindra", "AR", "New Zealand", True, "CSK", 84, 85, 66, 8.00, "Classy Left-Hander + Useful Spin"),
    (66, "Will Jacks", "AR", "England", True, "MI", 84, 86, 62, 8.00, "Century Hitter + Powerplay Off-Spin"),
    (67, "Mitchell Santner", "AR", "New Zealand", True, "MI", 82, 68, 84, 6.00, "Ultra-Economical Finger Spinner"),
    (68, "Rahul Tewatia", "AR", "India", False, "GT", 81, 82, 60, 6.50, "Last-Over Miracle Chaser"),
    (69, "Shardul Thakur", "AR", "India", False, "CSK", 79, 64, 79, 4.50, "Partnership Breaker + Cameos"),
    (70, "Romario Shepherd", "AR", "West Indies", True, "RCB", 80, 78, 76, 5.00, "Brutal Death-Over Striker + Pace"),

    # --- BOWLERS (30) ---
    (71, "Jasprit Bumrah", "BOWL", "India", False, "MI", 98, 22, 99, 24.00, "Cheat Code | Econ 6.8 | Yorker King"),
    (72, "Rashid Khan", "BOWL", "Afghanistan", True, "GT", 96, 62, 96, 20.50, "Best T20 Leg-Spinner | Clutch Bat"),
    (73, "Arshdeep Singh", "BOWL", "India", False, "PBKS", 92, 20, 93, 17.50, "Left-Arm Swing + Death Specialist"),
    (74, "Mohammed Shami", "BOWL", "India", False, "SRH", 90, 18, 92, 13.50, "Seam Position Master | Wicket Taker"),
    (75, "Trent Boult", "BOWL", "New Zealand", True, "MI", 91, 22, 92, 14.00, "First-Over Wicket Machine"),
    (76, "Kagiso Rabada", "BOWL", "South Africa", True, "GT", 90, 30, 91, 13.00, "Express Pace + Strike Rate Legend"),
    (77, "Mitchell Starc", "BOWL", "Australia", True, "DC", 90, 32, 91, 13.50, "Big-Match Left-Arm Thunderbolt"),
    (78, "Kuldeep Yadav", "BOWL", "India", False, "DC", 91, 24, 92, 14.50, "Left-Arm Wrist Spin Magician"),
    (79, "Yuzvendra Chahal", "BOWL", "India", False, "PBKS", 90, 14, 92, 15.00, "All-Time IPL Leading Wicket-Taker"),
    (80, "Varun Chakaravarthy", "BOWL", "India", False, "KKR", 91, 16, 92, 14.50, "Unreadable Mystery Spinner"),
    (81, "Mohammed Siraj", "BOWL", "India", False, "GT", 88, 18, 89, 12.00, "Fiery New-Ball Aggressor"),
    (82, "Matheesha Pathirana", "BOWL", "Sri Lanka", True, "CSK", 90, 12, 92, 13.50, "Slingy Death-Over Specialist"),
    (83, "Josh Hazlewood", "BOWL", "Australia", True, "RCB", 90, 18, 91, 13.50, "Relentless Hard-Length Metronome"),
    (84, "Bhuvneshwar Kumar", "BOWL", "India", False, "RCB", 86, 30, 87, 9.50, "2x Purple Cap | Swing Master"),
    (85, "Ravi Bishnoi", "BOWL", "India", False, "LSG", 87, 18, 88, 11.00, "Zippy Googly Specialist"),
    (86, "Harshit Rana", "BOWL", "India", False, "KKR", 86, 28, 87, 10.00, "Hit-the-Deck Enforcer | Attitude"),
    (87, "Mayank Yadav", "BOWL", "India", False, "LSG", 86, 16, 89, 11.00, "155 kmph Raw Express Pace"),
    (88, "Noor Ahmad", "BOWL", "Afghanistan", True, "CSK", 86, 22, 87, 10.00, "Young Left-Arm Wrist Spinner"),
    (89, "Jofra Archer", "BOWL", "England", True, "RR", 87, 36, 88, 11.50, "High-Pace Bounce & Yorkers"),
    (90, "T Natarajan", "BOWL", "India", False, "DC", 85, 12, 87, 9.50, "Consistent Left-Arm Yorker Pro"),
    (91, "Avesh Khan", "BOWL", "India", False, "LSG", 83, 18, 84, 7.50, "Strong Death & Middle-Over Option"),
    (92, "Prasidh Krishna", "BOWL", "India", False, "RR", 84, 14, 85, 8.50, "Tall Bounce-Extracting Quick"),
    (93, "Sandeep Sharma", "BOWL", "India", False, "RR", 83, 16, 84, 7.00, "Underrated Powerplay & Death Ace"),
    (94, "Deepak Chahar", "BOWL", "India", False, "MI", 82, 34, 83, 7.00, "Swing Specialist + Useful Bat"),
    (95, "Khaleel Ahmed", "BOWL", "India", False, "CSK", 82, 14, 83, 6.50, "Left-Arm Powerplay Angle"),
    (96, "Wanindu Hasaranga", "BOWL", "Sri Lanka", True, "RR", 85, 52, 86, 8.50, "Wicket-Taking Leggie + Handy Bat"),
    (97, "Harshal Patel", "BOWL", "India", False, "SRH", 84, 28, 85, 8.00, "2x Purple Cap | Slower-Ball Craft"),
    (98, "Lockie Ferguson", "BOWL", "New Zealand", True, "PBKS", 81, 20, 82, 5.50, "150 kmph Enforcer"),
    (99, "Mukesh Kumar", "BOWL", "India", False, "DC", 80, 14, 81, 5.50, "Accurate Seam & Reverse Swing"),
    (100, "Maheesh Theekshana", "BOWL", "Sri Lanka", True, "RR", 82, 20, 83, 6.00, "Carrom-Ball Powerplay Control"),
]


class Command(BaseCommand):
    help = "Seeds the database with 100 top IPL 2027 players across BAT, WK, AR, BOWL."

    def handle(self, *args, **options):
        created_count = 0
        updated_count = 0
        for (
            rank, name, role, country, is_overseas, prev_team,
            star, bat, bowl, projected, stats
        ) in PLAYERS_DATA:
            _, created = Player.objects.update_or_create(
                name=name,
                defaults={
                    "pool_rank": rank,
                    "role": role,
                    "country": country,
                    "is_overseas": is_overseas,
                    "previous_team": prev_team,
                    "star_rating": star,
                    "batting_rating": bat,
                    "bowling_rating": bowl,
                    "base_price": Decimal("1.00"),
                    "projected_value": Decimal(str(projected)),
                    "stats_summary": stats,
                },
            )
            if created:
                created_count += 1
            else:
                updated_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(PLAYERS_DATA)} IPL players "
                f"({created_count} created, {updated_count} updated)."
            )
        )

