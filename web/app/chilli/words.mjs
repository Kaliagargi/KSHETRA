// Model output is limited to this vocabulary. No generated treatment text.
export const dictionary = {
  curl: "Curled margins|मुड़े किनारे|વળેલી કિનારી",
  yellow: "Yellowing|पीलापन|પીળાશ",
  mottled: "Patchy colouring|चितकबरा रंग|ધાબાવાળો રંગ",
  stunted: "Small new leaves|छोटी नई पत्तियाँ|નાનાં નવાં પાન",
  silvery: "Silvery streaks|चाँदी जैसी धारियाँ|ચાંદી જેવી રેખાઓ",
  spots: "Spots|धब्बे|ડાઘ",
  insects: "Insects visible|कीड़े दिखे|જીવાત દેખાય છે",
  wilt: "Wilting|मुरझाना|કરમાવું",
  holes: "Holes|छेद|કાણાં",
  dry: "Dry edges|सूखे किनारे|સૂકી કિનારી",
  virus: "Viral leaf curl|विषाणु जनित मरोड़|વાઇરસથી પાન વળવાં",
  thrips: "Thrips|थ्रिप्स|થ્રિપ્સ",
  mites: "Broad mites|माइट|કથીરી",
  whitefly: "Whiteflies|सफेद मक्खी|સફેદ માખી",
  aphids: "Aphids|माहू|મોલો",
  nutrient: "Nutrient imbalance|पोषण असंतुलन|પોષક તત્ત્વોનું અસંતુલન",
  water: "Water stress|पानी का तनाव|પાણીનો તણાવ",
  spray: "Spray injury|छिड़काव से क्षति|છંટકાવથી નુકસાન",
  infection: "Other infection|अन्य संक्रमण|અન્ય ચેપ",
  underside: "Do you see insects under young leaves?|नई पत्तियों के नीचे कीड़े हैं?|નવાં પાન નીચે જીવાત છે?",
  spread: "Are neighbouring plants affected?|पास के पौधों में भी लक्षण हैं?|પાસના છોડમાં પણ લક્ષણો છે?",
  growth: "Is new growth worse affected?|नई पत्तियों पर अधिक असर है?|નવાં પાન વધુ અસરગ્રસ્ત છે?",
  sprayed: "Was there a recent spray?|हाल में छिड़काव हुआ?|તાજેતરમાં છંટકાવ કર્યો?",
  watered: "Was irrigation interrupted?|सिंचाई रुक गई थी?|સિંચાઈ અટકી હતી?",
  flies: "Do white insects fly up when leaves move?|पत्तियाँ हिलाने पर सफेद कीड़े उड़ते हैं?|પાન હલાવતાં સફેદ જીવાત ઊડે છે?",
  rapid: "Did symptoms start suddenly?|लक्षण अचानक आए?|લક્ષણો અચાનક દેખાયા?",
  soil: "Is the soil still very wet?|मिट्टी अभी बहुत गीली है?|જમીન હજુ ભીની છે?",
  leaf: "Affected leaf|प्रभावित पत्ती|અસરગ્રસ્ત પાન",
  back: "Leaf underside|पत्ती का निचला भाग|પાનની નીચે",
  plant: "Whole plant|पूरा पौधा|આખો છોડ",
  nearby: "Nearby plants|पास के पौधे|પાસના છોડ",
  pest: "Insect close-up|कीड़े का पास से चित्र|જીવાતનો નજીકથી ફોટો",
  fruit: "Fruit or stem|फल या तना|ફળ કે ડાળી",
  limited: "Limited evidence|सीमित संकेत|મર્યાદિત પુરાવા",
  moderate: "Some visual support|कुछ दृश्य संकेत|કેટલાક દૃશ્ય સંકેત",
  inspect: "Inspect the plant|पौधे की जाँच करें|છોડ તપાસો",
  retake: "Retake photo in daylight|दिन में फिर फोटो लें|દિવસના પ્રકાશમાં ફરી ફોટો લો",
  unrelated: "No usable chilli view|मिर्च साफ नहीं दिखी|મરચાંનો યોગ્ય ફોટો નથી",
  clear: "No obvious symptom seen|स्पष्ट लक्षण नहीं दिखे|સ્પષ્ટ લક્ષણ દેખાયું નથી",
  unknown: "Inconclusive|अनिश्चित|અનિશ્ચિત",
  yes: "Yes|हाँ|હા", no: "No|नहीं|ના", unsure: "Not sure|पता नहीं|ખબર નથી",
  skip: "Skip|छोड़ें|છોડો",
  district: "District|ज़िला|જિલ્લો", village: "Village|गाँव|ગામ",
  variety: "Variety|किस्म|જાત", age: "Age in days|उम्र (दिन)|ઉંમર (દિવસ)",
  stage: "Growth stage|विकास अवस्था|વિકાસનો તબક્કો", onset: "First seen|पहली बार दिखा|પ્રથમ દેખાયું",
  share: "Plants affected (%)|प्रभावित पौधे (%)|અસરગ્રસ્ત છોડ (%)",
  pesticide: "Last spray|पिछला छिड़काव|છેલ્લો છંટકાવ", fertiliser: "Fertiliser|खाद|ખાતર",
  irrigation: "Watering schedule|सिंचाई|સિંચાઈ", notes: "What changed?|क्या बदला?|શું બદલાયું?"
};
export const signs = "curl yellow mottled stunted silvery spots insects wilt holes dry".split(" ");
export const causes = "virus thrips mites whitefly aphids nutrient water spray infection".split(" ");
export const questions = "underside spread growth sprayed watered flies rapid soil".split(" ");
export const views = "leaf back plant nearby pest fruit".split(" ");
export const fields = "district village variety age stage onset share pesticide fertiliser irrigation notes".split(" ");
export const answers = ["yes", "no", "unsure", "skip"];
export const states = ["inspect", "retake", "unrelated", "clear", "unknown"];
export const languages = ["English", "हिन्दी", "ગુજરાતી"];
export function translator(index) {
  return (key) => (dictionary[key] ?? key).split("|")[index] || key.split("|")[0];
}
