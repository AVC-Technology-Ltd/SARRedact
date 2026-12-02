"""Word lists used to recognise people's names in UK documents."""

# Common first names in the UK (lower case). Not exhaustive: names that are not in this
# list are still found after a title (Mr, Mrs, Dr...), after "Dear", in "Name:" style
# fields and in sign-offs, and every other occurrence of a found name is linked to it.
FIRST_NAMES = set("""
aaron abbie abby abdul abdullah abigail ada adam adele adrian agnes ahmed aidan aiden aileen
aimee aisha alan alana alastair albert alec alesha alex alexa alexander alexandra alexis alfie
alfred ali alice alicia alison alistair allan allison alma amanda amar amber amelia amelie amina
amir amit amy ana andre andrea andreea andrew andy angela angus anil anita ann anna anne
annabel annabelle annette annie anthony antonio anya archie arjun arlo arthur ashley ashton
asif aston aurora austin ava avril ayaan ayesha barbara barry basil beatrice beatrix becky ben
benjamin bernadette bernard beth bethan bethany betty beverley bilal billy blake bobby bogdan
bonnie brandon brenda brendan brian bridget brooke bruce bryan caitlin callum calum calvin
cameron camilla cara carl carla carly carmen carol caroline carolyn casey cassie catherine
cathy charles charlie charlotte chelsea cheryl chloe chris christian christina christine
christopher ciara ciaran claire clara clare clifford clive cody colin connor conor craig
dale damian damien dan daniel daniela danielle danny darius darren darryl dave david dawid
dean debbie deborah declan dee denise dennis derek dermot desmond diana diane dominic donald
donna doreen dorothy douglas duncan dylan eamon edith edward edwin eileen elaine eleanor
elena eli elias elijah elise elizabeth ella ellen ellie elliot elliott eloise elsie emil
emilia emily emma eric erin esme esther ethan eugene eva evan evelyn evie ewan faisal farah
fatima fay felix fergus finlay finley finn fiona florence francesca frances francis frank
frankie freddie frederick freya gabriel gabriella gail gareth garry gary gavin gemma geoffrey
george georgia georgina gerald geraldine gerard gillian gina glen glenn glenys gordon graeme
graham greg gregory gwen gwyneth hamza hannah harley harriet harrison harry harvey hassan
hayden hayley hazel heather heidi helen helena henry hollie holly hugh hugo iain ian ibrahim
imogen imran irene iris isaac isabel isabella isabelle isaiah isla ismail ivan ivy jack
jackie jackson jacob jacqueline jade jaden jake james jamie jan jane janet janice jasmine
jason jayden jean jeanette jeff jeffrey jenna jennifer jenny jeremy jessica jill jim jimmy
joan joanna joanne jodie joe joel joey john johnny jonathan jordan joseph josephine josh
joshua joyce judith judy julia julian julie justin kai kamil karen karl kate katherine
kathleen kathryn katie katy kayla kayleigh keith kelly kenneth kerry kevin kieran kim
kimberley kirsty kyle lacey laila lara laura lauren lawrence layla leah lee leigh leo leon
leonard lesley leslie lewis liam lilian lillian lily linda lindsay lindsey lisa logan lola
lorna lorraine louis louisa louise lucas lucia lucy luke lydia lynda lynn lynne madeleine
madison maisie malcolm mandy manuel marc marcus margaret maria marian marie marilyn marion
marjorie marta martha martin martyn mary maryam mason matilda matthew maureen max maya megan
melanie melissa mia michael michaela michelle mike mila millie mohammad mohammed molly mollie
morgan muhammad mustafa nadia naomi natalie natasha nathan neil nia niall nicholas nicola
nicole nigel nikita noah noel norman oliver olivia omar oscar owen paige pamela patricia
patrick paul paula pauline pawel penelope peter philip phillip phoebe piotr poppy priya
rachael rachel rahul raj rajesh ralph raymond rebecca rebekah reece rhys richard ricky riley
rita robert roberta robin rohan ronald ronan ross rowan roxanne ruby rupert russell ruth
ryan sabrina sadie sally sam samantha samir samuel sandra sara sarah sasha scarlett scott
sean sebastian shabana shane shannon sharon shaun sheila shirley sian sienna simon sinead
sofia sonia sophia sophie stacey stanley stefan stella stephanie stephen steve steven stewart
stuart susan suzanne sylvia tanya tara teresa terence terry thea theo theodore theresa thomas
tiffany timothy tina toby tom tommy tony tracey tracy trevor tyler valerie vanessa vera
veronica vicky victor vincent violet vivienne wayne wendy william willow yasmin yusuf yvonne
zac zachary zainab zak zara zoe zofia
""".split())

# First names that are also ordinary words. They count as names only next to a surname
# or title, never on their own.
COMMON_WORDS = set("""
amber april art august autumn bill bob bonnie brook carol chase chris dawn dean dee eve faith
frank gay glen grace guy hazel heather holly hope ivy jack jade jean joy june lily mark max
may miles pat penny rich ricky rob robin rose ruby sage scarlett shannon sky summer sunny
victoria violet will willow
""".split())

TITLES = ("Mr", "Mrs", "Ms", "Miss", "Mx", "Dr", "Prof", "Professor", "Sir", "Dame", "Lady",
          "Lord", "Rev", "Revd", "Reverend", "Cllr", "Councillor", "Fr", "Sr", "PC", "DC", "DS",
          "DI", "Sgt", "Insp", "Inspector", "Constable", "Sergeant", "Nurse", "Matron")

# Capitalised words that cannot be part of a person's name.
STOP_WORDS = set("""
a about after all also an and any are as at be because been before but by can could dear do
does for from had has have he her here hers him his how i if in into is it its me might
my no not now of on or our out she should so some than that the their them then there these
they this those to under up upon us was we were what when where which while who why with
would you your yours
monday tuesday wednesday thursday friday saturday sunday mon tue tues wed thu thur thurs fri sat sun
january february march september october november december
jan feb mar apr jun jul aug sep sept oct nov dec
road rd street st avenue ave lane ln close drive way ct crescent place gardens terrace
grove row square mews walk view parade vale wharf yard fields meadow
house flat apartment building estate centre center
school academy college university council department dept team office service services unit
trust nhs hospital surgery practice clinic police station ltd limited plc llp inc group company
board committee authority agency government ministry court tribunal bank society association
church club foundation charity partnership solicitors
re ref reference subject page date tel phone mobile email fax address postcode dob date
regards sincerely faithfully thanks thank kind best wishes yours dear hi hello
sir madam madame gentlemen colleague colleagues all team
uk gb england scotland wales ireland britain british english london
sar gdpr data protection act request subject access information personal
mr mrs ms miss mx dr
""".split())

ORG_WORDS = set("""
school academy college university council department dept team office service services trust
nhs hospital surgery practice clinic police ltd limited plc llp inc group company board
committee authority agency government ministry tribunal bank society association church club
foundation charity partnership solicitors hr it finance payroll admin reception
""".split())

STREET_SUFFIXES = (
    "Road", "Rd", "Street", "St", "Avenue", "Ave", "Lane", "Ln", "Close", "Cl", "Drive", "Dr",
    "Way", "Court", "Ct", "Crescent", "Cres", "Place", "Pl", "Gardens", "Gdns", "Terrace", "Tce",
    "Grove", "Gr", "Park", "Row", "Square", "Sq", "Hill", "Mews", "Walk", "View", "Rise", "Green",
    "Parade", "Vale", "Wharf", "Yard", "Fields", "Meadow", "Meadows", "Mead", "Chase", "Gate",
    "Croft", "End", "Wynd", "Brae", "Boulevard", "Approach", "Bank", "Hollow", "Heights")
