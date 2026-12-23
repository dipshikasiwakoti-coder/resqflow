from flask import Flask              # get Flask

app = Flask(__name__)                # create your website

@app.route("/")                      # for the home page...
def home():                          # ...run this function
    return "ResQFlow"                # ...and show this text