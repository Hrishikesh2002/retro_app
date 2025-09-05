import json
import os
from flask import Flask, request, jsonify, render_template
from aizynthfinder.aizynthfinder import AiZynthFinder

# Initialize the Flask application
app = Flask(__name__)

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "config.yml")

def initialize_finder():
    """Initialize AiZynthFinder with all necessary policies"""
    try:
        finder = AiZynthFinder(configfile=CONFIG_FILE)
        
        # Select policies
        finder.expansion_policy.select("uspto")
        print("Expansion policy 'uspto' selected")
        
        try:
            finder.filter_policy.select("uspto")
            print("Filter policy 'uspto' selected")
        except Exception as e:
            print(f"Warning: Could not select filter policy: {e}")
        
        try:
            finder.stock.select("zinc")
            print("Stock policy 'zinc' selected")
        except Exception as e:
            print(f"Warning: Could not select stock policy: {e}")
        
        return finder
        
    except Exception as e:
        print(f"Error loading AiZynthFinder models: {e}")
        return None

finder = initialize_finder()

@app.route("/")
def index():
    """Serve the main frontend page"""
    return render_template('index.html')

def extract_reactions_from_tree(reaction_tree):
    """Extract reaction information from AiZynthFinder ReactionTree object"""
    reactions = []
    
    try:
        # ReactionTree typically has methods like reactions() or nodes
        if hasattr(reaction_tree, 'reactions'):
            # Try to get reactions directly - this returns a generator
            tree_reactions = reaction_tree.reactions()
            print(f"ReactionTree.reactions() returned a generator")
            
            # Convert generator to list to process reactions
            reaction_list = list(tree_reactions)
            print(f"Found {len(reaction_list)} reactions in tree")
            
            for reaction in reaction_list:
                # Process each reaction object
                reaction_data = {}
                
                # Try to extract SMILES representation
                if hasattr(reaction, 'reaction_smiles'):
                    if callable(reaction.reaction_smiles):
                        reaction_data['reaction_smiles'] = reaction.reaction_smiles()
                    else:
                        reaction_data['reaction_smiles'] = reaction.reaction_smiles
                elif hasattr(reaction, 'smiles'):
                    reaction_data['reaction_smiles'] = reaction.smiles
                
                # Try to extract reactants - FIXED VERSION
                if hasattr(reaction, 'reactants'):
                    reactants = reaction.reactants if not callable(reaction.reactants) else reaction.reactants()
                    if reactants:
                        reactants_smiles = []
                        # Handle nested tuple structure: ((mol1, mol2),) -> (mol1, mol2)
                        if isinstance(reactants, tuple) and len(reactants) > 0:
                            # If first element is a tuple, unpack it
                            if isinstance(reactants[0], tuple):
                                actual_reactants = reactants[0]
                            else:
                                actual_reactants = reactants
                        else:
                            actual_reactants = reactants
                        
                        # Extract SMILES from each molecule
                        for mol in actual_reactants:
                            mol_smiles = getattr(mol, 'smiles', str(mol))
                            reactants_smiles.append(mol_smiles)
                        
                        reaction_data['reactants'] = reactants_smiles
                
                # Try to extract products  
                if hasattr(reaction, 'products'):
                    products = reaction.products if not callable(reaction.products) else reaction.products()
                    if products:
                        reaction_data['products'] = [
                            getattr(mol, 'smiles', str(mol)) for mol in products
                        ]
                
                # Try to get reaction from mol property
                if hasattr(reaction, 'mol') and hasattr(reaction.mol, 'smiles'):
                    if not reaction_data.get('products'):
                        reaction_data['products'] = [reaction.mol.smiles]
                
                # Try to extract metadata
                if hasattr(reaction, 'metadata'):
                    reaction_data['metadata'] = reaction.metadata
                
                # Add the reaction if we extracted something useful
                if reaction_data:
                    reactions.append(reaction_data)
                else:
                    # Fallback: try to get string representation and parse
                    reaction_str = str(reaction)
                    print(f"Reaction object string: {reaction_str}")
                    
                    # Look for SMILES pattern in string
                    import re
                    smiles_match = re.search(r'([A-Za-z0-9@\[\]()=#\-+\.]+>>?[A-Za-z0-9@\[\]()=#\-+\.]+)', reaction_str)
                    if smiles_match:
                        reaction_smiles = smiles_match.group(1)
                        if '>>' in reaction_smiles:
                            parts = reaction_smiles.split('>>')
                            reaction_data = {
                                'reaction_smiles': reaction_smiles,
                                'reactants': parts[1].split('.') if '.' in parts[1] else [parts[1]],
                                'products': parts[0].split('.') if '.' in parts[0] else [parts[0]]
                            }
                            reactions.append(reaction_data)
                
        elif hasattr(reaction_tree, 'molecules'):
            # Alternative approach - get molecules and infer reactions
            molecules = reaction_tree.molecules()
            print(f"ReactionTree.molecules() returned: {len(molecules)} molecules")
            
            # Look for reaction information in molecules
            for mol in molecules:
                if hasattr(mol, 'parent') and mol.parent:
                    # This molecule was created from a reaction
                    reaction_data = {
                        'product_smiles': getattr(mol, 'smiles', str(mol)),
                        'reactant_smiles': [getattr(parent, 'smiles', str(parent)) for parent in mol.parent.children if parent != mol] if hasattr(mol.parent, 'children') else []
                    }
                    reactions.append(reaction_data)
        
        elif hasattr(reaction_tree, 'graph'):
            # Try graph-based extraction
            graph = reaction_tree.graph()
            print(f"ReactionTree.graph() returned graph with {len(graph.nodes())} nodes")
            
            # Process graph nodes to find reactions
            for node in graph.nodes():
                if hasattr(node, 'reaction') and node.reaction:
                    reactions.append(node.reaction)
        
        # If still no reactions found, try direct inspection
        if not reactions:
            print("Trying direct attribute inspection...")
            attrs = [attr for attr in dir(reaction_tree) if not attr.startswith('_')]
            print(f"Available attributes: {attrs}")
            
            # Try to get more information about the reaction tree structure
            for attr_name in ['nodes', 'root', 'leafs', 'depth']:
                if hasattr(reaction_tree, attr_name):
                    attr_value = getattr(reaction_tree, attr_name)
                    if callable(attr_value):
                        try:
                            result = attr_value()
                            print(f"{attr_name}(): {type(result)} - {result}")
                        except Exception as e:
                            print(f"Error calling {attr_name}(): {e}")
                    else:
                        print(f"{attr_name}: {type(attr_value)} - {attr_value}")
            
            # Try to extract from string representation as last resort
            tree_str = str(reaction_tree)
            print(f"ReactionTree string representation: {tree_str[:500]}...")
            
            # Try to extract SMILES patterns from string representation
            import re
            smiles_patterns = re.findall(r'[A-Za-z0-9@\[\]()=#\-+\.]+>>?[A-Za-z0-9@\[\]()=#\-+\.]+', tree_str)
            for pattern in smiles_patterns:
                if '>>' in pattern:
                    parts = pattern.split('>>')
                    if len(parts) == 2:
                        reactions.append({
                            'reaction_smiles': pattern,
                            'reactants': parts[1].split('.') if '.' in parts[1] else [parts[1]],
                            'products': parts[0].split('.') if '.' in parts[0] else [parts[0]]
                        })
    
    except Exception as e:
        print(f"Error in extract_reactions_from_tree: {e}")
        import traceback
        traceback.print_exc()
    
    print(f"Final extracted reactions count: {len(reactions)}")
    return reactions


def process_reaction_step(reaction, step_number):
    """Process a single reaction step, handling different formats"""
    step = {
        "step_number": step_number,
        "reaction_type": str(type(reaction).__name__) if hasattr(reaction, '__class__') else "unknown"
    }
    
    # Handle dictionary-based reactions
    if isinstance(reaction, dict):
        if 'reaction_smiles' in reaction:
            step["reaction_smiles"] = reaction['reaction_smiles']
        elif 'smiles' in reaction:
            step["reaction_smiles"] = reaction['smiles']
        elif 'rxn_smiles' in reaction:
            step["reaction_smiles"] = reaction['rxn_smiles']
            
        if 'reactants' in reaction:
            step["reactants"] = [
                mol if isinstance(mol, str) else getattr(mol, 'smiles', str(mol))
                for mol in reaction['reactants']
            ]
        elif 'precursors' in reaction:
            step["reactants"] = [
                mol if isinstance(mol, str) else getattr(mol, 'smiles', str(mol))
                for mol in reaction['precursors']
            ]
        elif 'reactant_smiles' in reaction:
            step["reactants"] = reaction['reactant_smiles']
            
        if 'products' in reaction:
            step["products"] = [
                mol if isinstance(mol, str) else getattr(mol, 'smiles', str(mol))
                for mol in reaction['products']
            ]
        elif 'product_smiles' in reaction:
            step["products"] = [reaction['product_smiles']]
            
        if 'metadata' in reaction:
            step["metadata"] = reaction['metadata']
            
    # Handle object-based reactions
    else:
        if hasattr(reaction, 'reaction_smiles'):
            step["reaction_smiles"] = reaction.reaction_smiles()
        elif hasattr(reaction, 'smiles'):
            step["reaction_smiles"] = reaction.smiles
            
        if hasattr(reaction, 'reactants'):
            reactants = reaction.reactants if not callable(reaction.reactants) else reaction.reactants()
            step["reactants"] = [getattr(mol, 'smiles', str(mol)) for mol in reactants]
            
        if hasattr(reaction, 'products'):
            products = reaction.products if not callable(reaction.products) else reaction.products()
            step["products"] = [getattr(mol, 'smiles', str(mol)) for mol in products]
            
        if hasattr(reaction, 'metadata'):
            step["metadata"] = reaction.metadata
            
        # Try to extract reaction SMILES from the reaction object
        if not step.get("reaction_smiles"):
            reaction_str = str(reaction)
            import re
            # Look for reaction SMILES pattern in string representation
            smiles_match = re.search(r'([A-Za-z0-9@\[\]()=#\-+\.]+>>?[A-Za-z0-9@\[\]()=#\-+\.]+)', reaction_str)
            if smiles_match:
                step["reaction_smiles"] = smiles_match.group(1)
    
    # Parse reaction SMILES to extract reactants and products if not already present
    if step.get("reaction_smiles") and (not step.get("reactants") or not step.get("products")):
        reaction_smiles = step["reaction_smiles"]
        if '>>' in reaction_smiles:
            parts = reaction_smiles.split('>>')
            if len(parts) == 2:
                # In retrosynthesis, format is typically: product>>reactants
                # Left side is the product being synthesized
                # Right side contains the reactants needed
                product_side = parts[0].strip()
                reactants_side = parts[1].strip()
                
                # Parse reactants (right side) - split by dots for multiple reactants
                if reactants_side and not step.get("reactants"):
                    # Fix: Filter out empty strings after splitting
                    reactants_list = [mol.strip() for mol in reactants_side.split('.') if mol.strip()]
                    step["reactants"] = reactants_list
                
                # Parse products (left side) - usually single product in retrosynthesis
                if product_side and not step.get("products"):
                    # Fix: Handle multiple products separated by dots
                    products_list = [mol.strip() for mol in product_side.split('.') if mol.strip()]
                    step["products"] = products_list
    
    # Clean up empty reactants/products lists - this was already correct
    if step.get("reactants") == [''] or step.get("reactants") == []:
        step["reactants"] = []
    if step.get("products") == [''] or step.get("products") == []:
        step["products"] = []
    
    return step

@app.route("/retrosynthesis", methods=["POST"])
def perform_retrosynthesis():
    """API endpoint to perform retrosynthesis."""
    if finder is None:
        return jsonify({"error": "AiZynthFinder models are not loaded."}), 503

    if not request.is_json:
        return jsonify({"error": "Request must be JSON"}), 400

    data = request.get_json()
    smiles = data.get("smiles")

    if not smiles:
        return jsonify({"error": "SMILES string is missing"}), 400

    try:
        # Set target and run search
        finder.target_smiles = smiles
        print(f"Target SMILES set: {smiles}")
        
        # Configure search parameters
        finder.config.max_transforms = 6
        finder.config.cutoff_cumulative = 300
        finder.config.cutoff_number = 100
        finder.config.iteration_limit = 100
        
        print("Starting tree search...")
        finder.tree_search()
        print(f"Tree search completed. Stats: {finder.search_stats}")
        
        print("Building routes...")
        finder.build_routes()
        
        if not finder.routes:
            return jsonify({
                "status": "No routes found",
                "target_smiles": smiles,
                "num_pathways_found": 0,
                "synthesis_routes": [],
                "search_stats": finder.search_stats
            })
        
        # Process routes - handle different route formats
        routes = []
        for i, route in enumerate(finder.routes):
            print(f"Route {i+1} type: {type(route)}")
            print(f"Route {i+1} keys: {list(route.keys()) if isinstance(route, dict) else 'Not a dict'}")
            
            route_info = {
                "route_index": i + 1,
                "target_smiles": smiles,
                "steps": [],
                "has_reaction_tree": False,
                "tree_info": "",
                "created_at_iteration": None
            }
            
            # Handle dictionary-based routes (which is what you're getting)
            if isinstance(route, dict):
                print(f"Route {i+1} dict contents: {list(route.keys())}")
                
                # Extract metadata first
                if 'route_metadata' in route:
                    metadata = route['route_metadata']
                    route_info["is_solved"] = metadata.get('is_solved', False)
                    route_info["created_at_iteration"] = metadata.get('created_at_iteration')
                
                # Extract score information
                if 'score' in route:
                    route_info["score"] = route['score']
                
                # Process the reaction tree
                if 'reaction_tree' in route:
                    reaction_tree = route['reaction_tree']
                    print(f"Processing ReactionTree for route {i+1}")
                    
                    try:
                        # Extract reactions from the ReactionTree object
                        reactions = extract_reactions_from_tree(reaction_tree)
                        print(f"Extracted {len(reactions)} reactions from tree")
                        
                        for j, reaction_data in enumerate(reactions):
                            step = process_reaction_step(reaction_data, j + 1)
                            route_info["steps"].append(step)
                            
                        if reactions:
                            route_info["has_reaction_tree"] = True
                            route_info["tree_info"] = f"Successfully extracted {len(reactions)} reaction steps"
                        else:
                            route_info["has_reaction_tree"] = True
                            route_info["tree_info"] = "ReactionTree present but no reactions extracted"
                            
                    except Exception as e:
                        print(f"Error extracting reactions from tree: {e}")
                        route_info["has_reaction_tree"] = True
                        route_info["tree_info"] = f"ReactionTree present but extraction failed: {str(e)}"
                
                # Check for other common route dictionary keys as fallback
                elif 'reactions' in route:
                    reactions = route['reactions']
                    print(f"Found reactions in dict: {len(reactions)} reactions")
                    
                    for j, reaction in enumerate(reactions):
                        step = process_reaction_step(reaction, j + 1)
                        route_info["steps"].append(step)
                        
                elif 'steps' in route:
                    steps = route['steps']
                    print(f"Found steps in dict: {len(steps)} steps")
                    
                    for j, step in enumerate(steps):
                        processed_step = process_reaction_step(step, j + 1)
                        route_info["steps"].append(processed_step)
                
                # Fallback metadata extraction
                if not route_info.get("is_solved"):
                    if 'is_solved' in route:
                        route_info["is_solved"] = route['is_solved']
                    elif 'solved' in route:
                        route_info["is_solved"] = route['solved']
                    else:
                        # Determine if solved based on presence of valid steps
                        route_info["is_solved"] = len(route_info["steps"]) > 0
                        
            # Handle object-based routes (your original code)
            elif hasattr(route, 'reactions'):
                print(f"Route has reactions attribute: {len(route.reactions)} reactions")
                for j, reaction in enumerate(route.reactions):
                    step = process_reaction_step(reaction, j + 1)
                    route_info["steps"].append(step)
                    
            elif hasattr(route, 'nodes'):
                print(f"Route has nodes attribute: {len(route.nodes)} nodes")
                route_info["has_reaction_tree"] = True
                route_info["tree_info"] = f"Contains {len(route.nodes)} nodes"
            
            # Add object-level attributes if present
            if hasattr(route, 'is_solved'):
                route_info["is_solved"] = route.is_solved
            if hasattr(route, 'total_cost'):
                route_info["total_cost"] = route.total_cost
            
            routes.append(route_info)

        response = {
            "status": "success",
            "target_smiles": smiles,
            "num_pathways_found": len(routes),
            "synthesis_routes": routes,
            "search_stats": finder.search_stats
        }
        
        return jsonify(response)

    except Exception as e:
        print(f"Error during retrosynthesis: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"error": f"Failed to perform retrosynthesis: {str(e)}"}), 500

@app.route("/health", methods=["GET"])
def health_check():
    """Health check endpoint"""
    if finder is None:
        return jsonify({"status": "unhealthy"}), 503
    
    # Safely extract policy names
    expansion_policies = []
    filter_policies = []
    stock_policies = []
    
    try:
        if hasattr(finder.expansion_policy, 'items'):
            if isinstance(finder.expansion_policy.items, dict):
                expansion_policies = list(finder.expansion_policy.items.keys())
            elif isinstance(finder.expansion_policy.items, list):
                expansion_policies = finder.expansion_policy.items
    except Exception:
        pass
    
    try:
        if hasattr(finder.filter_policy, 'items'):
            if isinstance(finder.filter_policy.items, dict):
                filter_policies = list(finder.filter_policy.items.keys())
            elif isinstance(finder.filter_policy.items, list):
                filter_policies = finder.filter_policy.items
    except Exception:
        pass
    
    try:
        if hasattr(finder.stock, 'items'):
            if isinstance(finder.stock.items, dict):
                stock_policies = list(finder.stock.items.keys())
            elif isinstance(finder.stock.items, list):
                stock_policies = finder.stock.items
    except Exception:
        pass
    
    return jsonify({
        "status": "healthy",
        "expansion_policies": expansion_policies,
        "filter_policies": filter_policies,
        "stock_policies": stock_policies
    })

if __name__ == "__main__":
    app.run(debug=True, port=3872)